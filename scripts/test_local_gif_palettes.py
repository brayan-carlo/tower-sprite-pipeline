"""Palette transport and compositing assertions derived from literal GIF pixels."""
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, GifImagePlugin
import local_animation_import as importer


RAMP=bytes(v for index in range(256) for v in (index,index,index))


def indexed(size, values, color=None):
    image=Image.new('P',size)
    image.putdata(values)
    palette=bytearray(RAMP)
    if color is not None:
        index,rgb=color;palette[index*3:index*3+3]=bytes(rgb)
    image.putpalette(palette)
    return image


def animation(frames, *, transparent=False, loop=0):
    """frames: (image, offset, disposal, delay), not decoder-derived expectations."""
    output=io.BytesIO()
    info={'background':50}
    if loop is not None: info['loop']=loop
    header,_=GifImagePlugin.getheader(frames[0][0].copy(),info=info)
    for block in header:output.write(block)
    for frame,offset,disposal,delay in frames:
        options=dict(duration=delay,disposal=disposal,include_color_table=True)
        if transparent: options['transparency']=0
        for block in GifImagePlugin.getdata(frame,offset=offset,**options):output.write(block)
    output.write(b';')
    return output.getvalue()


class LocalGifPaletteTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)

    def ingest(self,raw):
        source=self.root/'input.gif';source.write_bytes(raw)
        policy=GifImagePlugin.LOADING_STRATEGY
        report=importer.ingest_gif(source,self.root/'intake')
        self.assertEqual(policy,GifImagePlugin.LOADING_STRATEGY)
        self.assertEqual(raw,Path(report['raw_path']).read_bytes())
        self.assertEqual(report,importer.ingest_gif(source,self.root/'intake'))
        decoded=[]
        for path in report['frame_paths']:
            with Image.open(path) as image:decoded.append(image.convert('RGBA').copy())
        return report,decoded

    def test_linear_gray_initial_palette_keeps_later_red(self):
        raw=animation([(indexed((2,1),[50,50]),(0,0),2,70),
                       (indexed((2,1),[51,51],(51,(255,0,0))),(0,0),2,120)])
        report,frames=self.ingest(raw)
        self.assertEqual((50,50,50,255),frames[0].getpixel((0,0)))
        self.assertEqual((255,0,0,255),frames[1].getpixel((0,0)))
        self.assertEqual([70,120],report['durations_ms'])
        self.assertEqual(190,report['duration_ms'])
        self.assertEqual(0,report['gif_loop'])

    def test_monochrome_valid_gif_and_absent_loop_remain_supported(self):
        raw=animation([(indexed((1,1),[50]),(0,0),1,90),
                       (indexed((1,1),[51]),(0,0),1,110)],loop=None)
        report,frames=self.ingest(raw)
        self.assertIsNone(report['gif_loop'])
        self.assertEqual([(50,50,50,255),(51,51,51,255)],[frame.getpixel((0,0)) for frame in frames])

    def test_offset_frames_obey_each_disposal_method(self):
        for disposal in (1,2,3):
            with self.subTest(disposal=disposal):
                raw=animation([(indexed((3,1),[50]*3),(0,0),1,80),
                               (indexed((1,1),[51],(51,(255,0,0))),(0,0),disposal,100),
                               (indexed((1,1),[52],(52,(0,255,0))),(1,0),1,120)])
                source=self.root/f'disposal-{disposal}.gif';source.write_bytes(raw)
                result=importer.ingest_gif(source,self.root/f'disposal-{disposal}')
                with Image.open(result['frame_paths'][2]) as frame:
                    self.assertEqual((255,0,0,255) if disposal==1 else (50,50,50,255),frame.getpixel((0,0)))
                    self.assertEqual((0,255,0,255),frame.getpixel((1,0)))
                    self.assertEqual((50,50,50,255),frame.getpixel((2,0)))

    def test_transparent_local_palette_preserves_previous_pixels(self):
        raw=animation([(indexed((2,1),[50,0]),(0,0),1,80),
                       (indexed((2,1),[0,51],(51,(255,0,0))),(0,0),1,100)],transparent=True)
        _,frames=self.ingest(raw)
        self.assertEqual(0,frames[0].getpixel((1,0))[3])
        self.assertEqual((50,50,50,255),frames[1].getpixel((0,0)))
        self.assertEqual((255,0,0,255),frames[1].getpixel((1,0)))

    def test_oversized_header_is_rejected_before_decode_or_output(self):
        raw=bytearray(animation([(indexed((1,1),[50]),(0,0),1,80)]))
        raw[6:10]=(65535).to_bytes(2,'little')*2
        source=self.root/'huge.gif';source.write_bytes(raw)
        with self.assertRaises(importer.AnimationImportError):
            importer.ingest_gif(source,self.root/'intake')
        self.assertFalse((self.root/'intake').exists())

    def test_frame_limit_and_truncated_input_never_publish(self):
        frames=[(indexed((1,1),[50+i%2]),(0,0),1,80) for i in range(301)]
        for label,raw in [('frames',animation(frames)),('truncated',b'GIF89a\x01')]:
            with self.subTest(label=label):
                source=self.root/f'{label}.gif';source.write_bytes(raw)
                with self.assertRaises(importer.AnimationImportError):
                    importer.ingest_gif(source,self.root/label)
                self.assertFalse((self.root/label).exists())

    def test_decoder_capability_failure_is_explicit_and_writes_nothing(self):
        verifier=getattr(importer,'_verify_gif_decoder',None)
        if verifier is not None:
            verifier.cache_clear();self.addCleanup(verifier.cache_clear)
        raw=animation([(indexed((1,1),[50]),(0,0),1,80),
                       (indexed((1,1),[51],(51,(255,0,0))),(0,0),1,100)])
        source=self.root/'input.gif';source.write_bytes(raw)
        with patch.object(importer._PalettePreservingGif,'_is_palette_needed',return_value=False):
            with self.assertRaisesRegex(importer.AnimationImportError,'GIF_DECODER_UNSUPPORTED'):
                importer.ingest_gif(source,self.root/'intake')
        self.assertFalse((self.root/'intake').exists())

    def test_existing_incorrect_intake_is_preserved_as_conflict(self):
        raw=animation([(indexed((1,1),[50]),(0,0),1,80),
                       (indexed((1,1),[51],(51,(255,0,0))),(0,0),1,100)])
        report,_=self.ingest(raw)
        output=Path(report['frame_paths'][1]);output.write_bytes(b'previous-intake-evidence')
        with self.assertRaisesRegex(importer.AnimationImportError,'OUTPUT_CONFLICT'):
            importer.ingest_gif(self.root/'input.gif',self.root/'intake')
        self.assertEqual(b'previous-intake-evidence',output.read_bytes())


if __name__=='__main__':unittest.main()
