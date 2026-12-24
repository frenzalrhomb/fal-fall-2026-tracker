import unittest
from winter_2027.collect_reactivation import compact, compare, control_ok, delta, distance

def rec(day, n):
    return {"observed_at":f"2026-12-{day:02}T09:00:00+00:00","metrics":{"watching_completed":n}}

class ReactivationTest(unittest.TestCase):
    def test_status_accepts_strings_and_zero(self):
        p={"id":1,"title":"A","statistics":{"status":dict(watching="10",completed="20",on_hold="0",dropped=0,plan_to_watch=4)}}
        self.assertEqual(compact(p,1)["metrics"]["watching_completed"],30)
        self.assertIsNone(compact(p,1)["metrics"]["rewatching"])
        del p["statistics"]["status"]["completed"]
        with self.assertRaises(ValueError): compact(p,1)
    def test_matched_growth(self):
        d=compare(rec(24,1000),rec(26,1100),[(rec(24,100),rec(26,102)),(rec(24,200),rec(26,204)),(rec(24,500),rec(26,510))],"watching_completed")
        self.assertAlmostEqual(d["excess_pp"],8)
        self.assertAlmostEqual(d["excess_users"],80)
        self.assertEqual(d["target"]["absolute"],100)
    def test_stale_and_single_day(self):
        self.assertIsNone(delta(rec(24,100),rec(24,200),"watching_completed"))
        d=compare(rec(24,100),rec(26,110),[(rec(24,100),rec(25,102))]*3,"watching_completed")
        self.assertIsNone(d["excess_pp"])
    def test_zero_denominator(self):
        d=compare(rec(24,0),rec(26,10),[(rec(24,100),rec(26,102))]*3,"watching_completed")
        self.assertIsNone(d["excess_pp"])
    def test_controls(self):
        a=dict(start_date="2025-01-01",end_date="2025-03-01",media_type="tv",status="finished_airing",num_list_users=10000,mean=7.5,num_episodes=12,genres=[{"id":1}])
        self.assertEqual(distance(a,a),0)
        self.assertIsNone(distance(a,{**a,"media_type":"movie"}))
        self.assertIsNone(distance(a,{**a,"num_list_users":100000}))
        self.assertTrue(control_ok({**a,"related_anime":[]},set()))
        self.assertFalse(control_ok({**a,"related_anime":[{"relation_type":"sequel","node":{"id":2}}]},set()))
        self.assertFalse(control_ok({**a,"related_anime":[{"relation_type":"side_story","node":{"id":2}}]},{2}))
