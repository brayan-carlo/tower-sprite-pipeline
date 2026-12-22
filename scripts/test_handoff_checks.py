"""Artificial timelines and observations, without Unity project access."""
import unittest
from handoff_checks import clip_swap,impact,crowd


class HandoffChecks(unittest.TestCase):
    def test_clip_override_and_references(self):
        before=dict(prefab_guid='A',clip_guid='B',binding='actor/sprite',initial_state='walk')
        instance=dict(name='child',file_direction='left',requested='left',flip_x=False,world_x=1)
        poses=list('abcdefgh')
        current=dict(before,frame_ms=100,duration_ms=800,expected_sprites=poses,
                     sampled_sprites=list(poses),instances=[instance])
        self.assertTrue(clip_swap(before,current)['passed'])
        current['instances'].append(dict(instance,name='override',world_x=-1))
        current.update(duration_ms=700,clip_guid='D',sampled_sprites=poses[:-1])
        self.assertEqual(clip_swap(before,current)['issues'],['clip_guid','references','duration','mirror/override'])
        current['instances'][-1]['flip_x']=True
        self.assertNotIn('mirror/override',clip_swap(before,current)['issues'])

    def test_impact_with_and_without_flight_at_two_speeds(self):
        for speed in (1,2):
            hit=400//speed
            release=100//speed
            case=dict(release=release,arrival=hit,last_visible=hit,mode='flight',first_signal=hit,
                      resolutions=[hit],tick_ms=10,lethal=True)
            for lethal in (True,False):
                self.assertTrue(impact(dict(case,lethal=lethal))['passed'])
            self.assertIn('target_disappears_early',impact(dict(case,last_visible=release))['issues'])
            self.assertIn('resolution_count',impact(dict(case,resolutions=[hit,hit]))['issues'])
            instant=dict(case,first_signal=release,last_visible=release,mode='instant',
                         resolutions=[release],trace=True)
            self.assertTrue(impact(instant)['passed'])
            self.assertFalse(impact(dict(instant,trace=False))['passed'])

    def test_two_actors_at_gate(self):
        a=dict(id='A',hand='right',touches_door=True,phase='contact',bar_obscured=False,
               support=[44,20],support_visible=True)
        b=dict(a,id='B',phase='recovery',bar_obscured=True,support_visible=False)
        alone=crowd([a])
        together=crowd([a,b])
        spaced=crowd([a,dict(b,support=[60,20],support_visible=True,bar_obscured=False)])
        self.assertFalse(alone['review'])
        self.assertTrue(together['coincident'])
        self.assertEqual(together['hidden_bars'],['B'])
        self.assertFalse(spaced['review'])
        for row in (alone,together,spaced):
            self.assertEqual(row['door_contacts'],['A/right'])
