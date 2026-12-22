"""All data below is synthetic fixture input, never published or written to assets."""
import datetime as dt
import importlib.util
import pathlib
import tempfile
import unittest
import xml.etree.ElementTree as ET

path=pathlib.Path(__file__).resolve().parents[1]/"scripts/update_stats.py"
spec=importlib.util.spec_from_file_location("stats",path)
stats=importlib.util.module_from_spec(spec)
spec.loader.exec_module(stats)
NOW=dt.date(2026,1,1)

def repos(count,start=0):
    return [{"id":i,"private":False,"owner":{"login":"test"},"stargazers_count":2} for i in range(start,start+count)]

def calendar(restricted=0):
    return {"data":{"user":{"contributionsCollection":{"restrictedContributionsCount":restricted,"contributionCalendar":{"totalContributions":5,"weeks":[{"contributionDays":[{"date":"2025-12-31","contributionCount":2},{"date":"2026-01-01","contributionCount":3}]}]}}}}}

class StatsTests(unittest.TestCase):
    def test_pagination(self):
        def get(path):
            return repos(100) if "page=1&" in path else repos(2,100)
        self.assertEqual(stats.public_repos("test",get),{"repos":102,"stars":204})
    def test_privacy(self):
        with self.assertRaises(stats.DataError):
            stats.public_calendar("test","fake",lambda *a:calendar(1))
    def test_counts(self):
        c=stats.public_calendar("test","fake",lambda *a:calendar())
        self.assertEqual(c["total"],5)
        self.assertEqual(c["source"],"calendar")
    def test_errors_preserve(self):
        old={"schema":1,"repos":{"repos":1,"stars":0,"verified":"2025-12-31"},"activity":{"source":"calendar","total":2,"days":{"2025-12-31":2},"verified":"2025-12-31"}}
        def bad(*a):
            raise OSError()
        new,errors=stats.refresh(old,"test","fake",NOW,bad)
        self.assertEqual(new,old)
        self.assertEqual(len(errors),2)
    def test_event_fallback(self):
        def get(path,*a):
            if path=="/graphql":
                return calendar(8)
            if "/repos?" in path:
                return repos(2)
            return [{"id":"a","created_at":"2026-01-01T04:00:00Z","public":True}]
        state,_=stats.refresh(stats.blank(),"test","fake",NOW,get)
        self.assertEqual(state["activity"]["source"],"events")
        self.assertEqual(state["activity"]["total"],1)
        self.assertIn("PUBLIC EVENTS / 90D",stats.stats_svg(state))
    def test_unknown_and_valid_xml(self):
        for mobile in (False,True):
            for value in (stats.stats_svg(stats.blank(),mobile),stats.calendar_svg(stats.blank(),mobile)):
                ET.fromstring(value)
                self.assertIn("UNMEASURED",value)
        with tempfile.TemporaryDirectory() as folder:
            stats.render(pathlib.Path(folder),stats.blank())
            self.assertEqual(len(list(pathlib.Path(folder).glob("assets/*.svg"))),4)
    def test_populated_activity_svg(self):
        state=stats.blank()
        state["activity"]={**stats.public_calendar("test","fake",lambda *a:calendar()),"verified":"2026-01-01"}
        for mobile in (False,True):
            svg=stats.calendar_svg(state,mobile)
            ET.fromstring(svg)
            self.assertIn("kepiActivityScan",svg)
            self.assertIn("prefers-reduced-motion",svg)
    def test_private_repository_refused(self):
        r=repos(1)
        r[0]["private"]=True
        with self.assertRaises(stats.DataError):
            stats.public_repos("test",lambda p:r)
    def test_incomplete_graphql_refused(self):
        c=calendar()
        c["data"]["user"]["contributionsCollection"]["contributionCalendar"]["totalContributions"]=100
        with self.assertRaises(stats.DataError):
            stats.public_calendar("test","fake",lambda *a:c)

if __name__=="__main__":
    unittest.main()

