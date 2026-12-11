"""Real legacy CLI/process regressions; only the provider boundary is simulated."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import tempfile
import unittest
from unittest.mock import patch

import test_sprite_pipeline as guide_tests
import test_sequential_reconstruction as sequential_tests


SCRIPTS = Path(__file__).resolve().parent
CLIENT = r"""import fs from 'node:fs';
const log = data => fs.appendFileSync(process.env.RECOVERY_LOG, JSON.stringify(data)+'\n');
const hold = async stage => {
  if (process.env.RECOVERY_HOLD === stage) {
    fs.writeFileSync(process.env.RECOVERY_READY, stage);
    while (!fs.existsSync(process.env.RECOVERY_RELEASE)) await new Promise(r=>setTimeout(r,10));
  }
};
export const fal = {queue:{
  submit: async () => {
    const run=JSON.parse(fs.readFileSync(process.env.RECOVERY_MANIFEST,'utf8'));
    log({op:'POST',before:run.fal_requests ?? run.requests,pid:process.pid});
    await hold('submit');
    return {request_id:'known-'+process.pid};
  },
  status: async (_model,{requestId}) => {
    log({op:'GET',id:requestId});await hold('status');return {status:'IN_PROGRESS'};
  },
  result: async () => {throw Error('Unexpected result download');}
}};
"""


class LegacyRecoveryTests(unittest.TestCase):
    def case(self, kind, stage='submit'):
        if kind == 'guide':
            fixture = guide_tests.SpritePipelineTests()
            fixture.setUp()
            self.addCleanup(fixture.tearDown)
            root = fixture.root
            _, manifest = fixture._prepare_run()
            command = [guide_tests.NODE, str(SCRIPTS/'fal_generate.mjs'), '--mode', 'real',
                       '--manifest', str(fixture.manifest_path), '--run-manifest', str(manifest),
                       '--pricing', str(fixture._write_pricing()),
                       '--request-input', str(fixture._write_request_input())]
            extra = {}
            field = 'fal_requests'
        else:
            fixture = sequential_tests.SequentialTransportTests()
            fixture.setUp()
            self.addCleanup(fixture.doCleanups)
            root, manifest = fixture.temp_root, fixture.run_manifest_path
            source=fixture.authorized_project/fixture.manifest['source_path']
            source.parent.mkdir(parents=True,exist_ok=True)
            source.write_bytes(fixture.test_source_path.read_bytes())
            run=json.loads(manifest.read_text())
            run.update(project_root=str(fixture.authorized_project),source_path=str(source))
            manifest.write_text(json.dumps(run),encoding='utf-8')
            marker=fixture.run_dir/'reports/prepared-run.json'
            marker_value=json.loads(marker.read_text());marker_value['project_root']=str(fixture.authorized_project)
            marker.write_text(json.dumps(marker_value),encoding='utf-8')
            for path, data in ((fixture.manifest_path,fixture.manifest),
                               (fixture.pricing_path,fixture.pricing), (fixture.request_path,fixture.request)):
                path.write_text(json.dumps(data),encoding='utf-8')
            command = [fixture.node, str(SCRIPTS/'fal_sequential_generate.mjs'),
                       '--manifest',str(fixture.manifest_path),'--run-manifest',str(manifest),
                       '--pricing',str(fixture.pricing_path),'--request-input',str(fixture.request_path)]
            extra = {'NODE_ENV':'test','FAKE_ROOT':str(root),
                     'TOWER_SPRITE_PROJECT_ROOT':str(fixture.authorized_project)}
            field = 'requests'
        client = root/'recovery-client.mjs'
        client.write_text(CLIENT,encoding='utf-8')
        env = dict(os.environ, FAL_KEY='offline-recovery-fixture',
                   PYTHONDONTWRITEBYTECODE='1', TOWER_SPRITE_PYTHON_EXE=sys.executable,
                   RECOVERY_MANIFEST=str(manifest), RECOVERY_HOLD=stage,
                   RECOVERY_LOG=str(root/'http.jsonl'),RECOVERY_READY=str(root/'ready'),
                   RECOVERY_RELEASE=str(root/'release'), **extra)
        return dict(command=command+['--client-module',str(client)],env=env,manifest=manifest,
                    root=root,field=field,fixture=fixture)

    def start(self, case, **env):
        process = subprocess.Popen(case['command'],env=dict(case['env'],**env),
                                   stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        def close():
            if process.poll() is None: process.kill()
            process.communicate(timeout=10)
        self.addCleanup(close)
        return process

    def wait_ready(self, case, child):
        deadline = time.monotonic()+15
        while time.monotonic()<deadline:
            if (case['root']/'ready').exists(): return
            if child.poll() is not None: self.fail(str(child.communicate()))
            time.sleep(.01)
        self.fail('Provider boundary was not reached')

    def actions(self, case):
        path=case['root']/'http.jsonl'
        return [json.loads(row) for row in path.read_text().splitlines()] if path.exists() else []

    def finish(self, child):
        stdout,stderr=child.communicate(timeout=15)
        self.assertIn(child.returncode,(0,2),stderr)
        return json.loads(stdout)

    def test_two_processes_submit_once_and_keep_one_cost(self):
        for kind in ('guide','sequential'):
            with self.subTest(kind=kind):
                case=self.case(kind)
                first=self.start(case);self.wait_ready(case,first)
                second=self.start(case)
                deadline=time.monotonic()+6
                while second.poll() is None and len([a for a in self.actions(case) if a['op']=='POST'])<2:
                    if time.monotonic()>deadline: break
                    time.sleep(.01)
                (case['root']/'release').touch()
                self.finish(first);self.finish(second)
                posts=[a for a in self.actions(case) if a['op']=='POST']
                self.assertEqual(1,len(posts),'Concurrent commands must not double-submit')
                records=json.loads(case['manifest'].read_text())[case['field']]
                self.assertEqual(1,len(records))
                self.assertEqual(1,records[0]['attempt'])
                self.assertAlmostEqual(.028 if kind=='guide' else .03,records[0]['estimated_cost_usd'])

    def test_killed_submit_retains_reserved_unknown_and_never_reposts(self):
        for kind in ('guide','sequential'):
            with self.subTest(kind=kind):
                case=self.case(kind)
                child=self.start(case);self.wait_ready(case,child)
                child.kill();child.communicate(timeout=10)
                result=self.finish(self.start(case,RECOVERY_HOLD=''))
                self.assertEqual('SUBMISSION_STATUS_UNKNOWN',result.get('reason'))
                records=json.loads(case['manifest'].read_text())[case['field']]
                self.assertEqual(1,len(records))
                self.assertIsNone(records[0]['request_id'])
                self.assertEqual('SUBMISSION_STATUS_UNKNOWN',records[0]['status'])
                self.assertGreater(records[0]['estimated_cost_usd'],0)
                self.assertEqual(1,len([a for a in self.actions(case) if a['op']=='POST']))

    def test_attempt_is_durable_before_provider_boundary(self):
        for kind in ('guide','sequential'):
            with self.subTest(kind=kind):
                case=self.case(kind,stage='')
                self.finish(self.start(case))
                before=self.actions(case)[0]['before']
                self.assertEqual(1,len(before))
                self.assertIsNone(before[0]['request_id'])
                self.assertEqual('SUBMISSION_STATUS_UNKNOWN',before[0]['status'])

    def test_killed_status_resumes_known_id_without_post(self):
        for kind in ('guide','sequential'):
            with self.subTest(kind=kind):
                case=self.case(kind,stage='status')
                child=self.start(case);self.wait_ready(case,child)
                child.kill();child.communicate(timeout=10)
                known=json.loads(case['manifest'].read_text())[case['field']][0]['request_id']
                result=self.finish(self.start(case,RECOVERY_HOLD=''))
                self.assertIn(known,result['request_ids'])
                self.assertEqual(1,len([a for a in self.actions(case) if a['op']=='POST']))

    def test_production_sdk_never_retries_or_follows_post_redirects(self):
        sdk_root=Path(os.environ.get('TOWER_SPRITE_TEST_SDK_ROOT',SCRIPTS.parent))
        sdk=sdk_root/'node_modules/@fal-ai/client/src/index.js'
        self.assertTrue(sdk.is_file(),'Install the pinned SDK externally and set TOWER_SPRITE_TEST_SDK_ROOT')
        for entry in ('default', 'singleton', 'instance', 'delegating'):
            for kind, failure in ((kind, failure) for kind in ('guide', 'sequential')
                                  for failure in ('network', '503', 'redirect', 'body')):
                with self.subTest(entry=entry,kind=kind,failure=failure):
                    case=self.case(kind,stage='')
                    preload=case['root']/'offline-sdk.mjs'
                    hook='export async function resolve(s,c,n){if(s==="@fal-ai/client")return {url:'+json.dumps(sdk.as_uri())+',shortCircuit:true};return n(s,c);}'
                    preload.write_text(r"""import {register} from 'node:module';
import fs from 'node:fs';import http from 'node:http';import https from 'node:https';
import net from 'node:net';import tls from 'node:tls';
register('data:text/javascript,'+encodeURIComponent(HOOK));
const deny=()=>{throw new DOMException('OFFLINE_ONLY','AbortError');};
http.request=http.get=https.request=https.get=net.connect=net.createConnection=tls.connect=deny;
net.Socket.prototype.connect=deny;
const timer=globalThis.setTimeout;globalThis.setTimeout=(f,ms,...args)=>{
 if(ms>0)fs.appendFileSync(process.env.RECOVERY_LOG,JSON.stringify({op:'retry-delay',ms})+'\n');
 return timer(f,0,...args);
};
globalThis.fetch=async(input,init={})=>{
 const op=String(init.method??(input instanceof Request?input.method:'GET')).toUpperCase();
 fs.appendFileSync(process.env.RECOVERY_LOG,JSON.stringify({op,redirect:init.redirect??null})+'\n');
 if(process.env.SDK_FAILURE==='network')throw new TypeError('offline network failure');
 if(process.env.SDK_FAILURE==='body')return new Response(new ReadableStream({start(controller){
  controller.error(Object.assign(new Error('offline body failure'),{code:'ECONNRESET'}));
 }}),{status:200,headers:{'content-type':'application/json'}});
 return new Response('{}',{status:process.env.SDK_FAILURE==='503'?503:302,
  headers:{'content-type':'application/json','location':'https://example.invalid/redirect'}});
};
""".replace('HOOK',json.dumps(hook)),encoding='utf-8')
                    command=case['command'][:-2]
                    if entry != 'default':
                        wrapper = case['root'] / 'real-sdk-wrapper.mjs'
                        options = '{fetch:(...args)=>globalThis.fetch(...args)}' if entry == 'delegating' else ''
                        wrapper.write_text('export { fal } from "@fal-ai/client";' if entry == 'singleton'
                                           else 'import { createFalClient } from "@fal-ai/client"; export const fal=createFalClient('+options+');',
                                           encoding='utf-8')
                        command += ['--client-module', str(wrapper)]
                    case['command']=[command[0],'--import',preload.as_uri(),*command[1:]]
                    case['env']['SDK_FAILURE']=failure
                    result=self.finish(self.start(case))
                    self.assertEqual('SUBMISSION_STATUS_UNKNOWN',result.get('reason'))
                    posts=[row for row in self.actions(case) if row['op']=='POST']
                    self.assertEqual(1,len(posts))
                    self.assertEqual('error',posts[0]['redirect'])
                    self.assertEqual([], [row for row in self.actions(case) if row['op']=='retry-delay'])
                    self.finish(self.start(case))
                    self.assertEqual(1,len([row for row in self.actions(case) if row['op']=='POST']))

    def test_python_writers_cannot_change_manifest_during_node_submit(self):
        for operation in ('run-prepared','next-request','resume','evaluate','assemble'):
            with self.subTest(operation=operation):
                kind='guide' if operation=='run-prepared' else 'sequential'
                case=self.case(kind)
                child=self.start(case);self.wait_ready(case,child)
                before=case['manifest'].read_bytes()
                fixture=case['fixture']
                if kind=='guide':
                    args=['sprite_pipeline.py','run-prepared','--manifest',str(fixture.manifest_path),
                          '--run-manifest',str(case['manifest']),'--rig-manifest',str(fixture.rig_path),
                          '--guide-assessment',str(fixture.valid_guide)]
                else:
                    args=['sequential_reconstruction.py',operation,'--run-manifest',str(case['manifest'])]
                    if operation=='evaluate':
                        args+=['--frame-index','1','--raw',str(fixture.run_dir/'raw/frame-01/missing.png')]
                    else:
                        args+=['--manifest',str(fixture.manifest_path)]
                        if operation in ('next-request','resume'):
                            args+=['--request-output',str(fixture.run_dir/'input/references/next.json')]
                result=subprocess.run([sys.executable,'-B',str(SCRIPTS/args[0]),*args[1:]],
                                      env=case['env'],capture_output=True,text=True,timeout=10)
                (case['root']/'release').touch();self.finish(child)
                self.assertEqual(2,result.returncode,result.stdout+result.stderr)
                payload=json.loads(result.stdout)
                self.assertIn('RUN_LOCKED',json.dumps(payload))
                # The final Node status update is allowed; no Python approval/rejection is.
                after=json.loads(case['manifest'].read_text())
                self.assertEqual(1,len(after[case['field']]))
                self.assertNotIn(after['state'],('GUIDE_REJECTED','TECHNICAL_REJECTED','READY_FOR_VISUAL_REVIEW'))
                self.assertEqual(json.loads(before).get('frames'),after.get('frames'))

    def test_interrupted_python_manifest_write_preserves_previous_complete_bytes(self):
        import sprite_pipeline
        import sequential_reconstruction
        for writer in (sprite_pipeline.write_json,sequential_reconstruction._write_json_atomic):
            with self.subTest(writer=writer.__module__), tempfile.TemporaryDirectory() as directory:
                target=Path(directory)/'run_manifest.json'
                original=b'{"requests":[{"request_id":"preserved-id"}]}'
                target.write_bytes(original)
                real_open=Path.open
                class PartialWriter:
                    def __init__(self,file): self.file=file
                    def __enter__(self): return self
                    def __exit__(self,*_): self.file.close()
                    def __getattr__(self,name): return getattr(self.file,name)
                    def write(self,payload):
                        self.file.write(payload[:13]);self.file.flush()
                        raise OSError('injected interrupted write')
                def intercepted(path,mode='r',*args,**kwargs):
                    file=real_open(path,mode,*args,**kwargs)
                    return PartialWriter(file) if 'w' in mode or 'x' in mode else file
                with patch.object(Path,'open',intercepted), self.assertRaisesRegex(OSError,'interrupted'):
                    writer(target,{'requests':[{'request_id':'new-id'}]})
                self.assertEqual(original,target.read_bytes())


if __name__=='__main__': unittest.main()
