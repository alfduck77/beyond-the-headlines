"""Reproduce the Dec 18 live failure and exercise the full request allocation offline."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from editorial import History, MIN_EPISODE_WORDS, MAX_EPISODE_WORDS, paragraph_digest
from test_story_recovery import load_pipeline
from test_redesign import article


def words(prefix, n):
    return " ".join([prefix + "alpha", prefix + "beta", prefix + "gamma"] * (n // 3)
                    + [prefix + "delta"] * (n % 3))


class EpisodeBudgetTests(unittest.TestCase):
    def test_447_words_are_sufficient_and_global_budget_is_unchanged(self):
        p = load_pipeline()
        target, goal, maximum = p.episode_section_budget(500, 487+478, [500,750])
        self.assertLessEqual(goal,447)
        self.assertGreaterEqual(maximum,500)
        self.assertEqual(target,500)
        target, goal, maximum = p.episode_section_budget(750, 487+478+447+338, [])
        self.assertGreaterEqual(goal, MIN_EPISODE_WORDS - sum(len(s.split()) for s in p.SECTIONS) - 1750)
        self.assertLessEqual(maximum+1750+sum(len(s.split()) for s in p.SECTIONS),MAX_EPISODE_WORDS)

    def test_full_episode_with_exact_health_failure_numbers_under_55_calls(self):
        p = load_pipeline()
        sdk = Mock()
        client = p.PacedGemini(sdk, max_calls=55)
        desks = list(p.SECTIONS)
        body = 0
        accepted = []
        report = {"attempts":[]}
        writes = []
        reviews = []
        lengths = [[125,126,126,55,55], [120,120,120,59,59],
                   [110,112,115,55,55], [112,113,110,82,83]]
        def draft(c, model, desk, story, evidence, target, kept):
            c.generate_content(contents="draft")
            sid = story["sources"][0]
            writes.append((desk, sid, target))
            if desk == desks[-1]:
                self.assertGreaterEqual(target, 660)
                return [{"text":words(f"deepangle{n}",150), "sources":story["sources"],
                         "assignment":{"angle":n}} for n in range(1,6)]
            ordinal = int(sid[1:]) % 10 - 1
            # The alternate would be too long if the old code chased a 3-word gap.
            if desk == desks[2] and ordinal >= 5:
                self.fail("Health made a needless alternate request after 447 approved words")
            n = lengths[desks.index(desk)][ordinal] if ordinal < 5 else 80
            self.assertLessEqual(n, story["max_words"])
            return [{"text":words(sid.lower(),n), "sources":[sid]}]
        def review(c, model, desk, rows, sources, history, prior, *args):
            c.generate_content(contents="review")
            reviews.append((desk,len(rows)))
            return [({"topic":f"topic {row['sources'][0]} {n} {desk}", "section":desk,
                      "sources":[sources[i]["url"] for i in row["sources"]],
                      "paragraph_sha256":paragraph_digest(row["text"]),
                      **({"angle":row["assignment"]["angle"]} if "assignment" in row else {})},
                     "",False) for n,row in enumerate(rows)]
        with tempfile.TemporaryDirectory() as tmp, patch.object(p.time,"sleep"), \
             patch.object(p,"draft_story",side_effect=draft), patch.object(p,"review_saved_draft",side_effect=review), \
             patch.object(p,"repeated_review_topic",return_value=False):
            # The live run made 12 calls labeling story options before writing.
            for _ in range(12):
                client.generate_content(contents="label")
            for index,(desk,base) in enumerate(p.SECTIONS.items()):
                ids = [index*10+i for i in range(1,9)]
                sources = {f"S{i:03}":article(i,desk,i) for i in ids}
                stories = [{"sources":[f"S{i:03}"],"alternate": i%10>5} for i in ids]
                if desk == desks[-1]:
                    stories = [{"sources":[f"S{ids[0]:03}",f"S{ids[1]:03}"],"alternate":False}]
                later = list(p.SECTIONS.values())[index+1:]
                target,goal,maximum = p.episode_section_budget(base,body,later)
                client.desk_limit = client.max_calls-p.reserved_calls(client,later)
                rows = p.draft_assigned_section(client,["primary","backup"],desk,target,goal,stories,
                                              sources,History(),accepted,Path(tmp),report,lambda:None,maximum=maximum)
                self.assertTrue(rows,desk)
                count = p.words_in(rows)
                if desk == desks[2]:
                    self.assertEqual(count,447)
                if desk == desks[-1]:
                    self.assertEqual(count,750)
                body += count
                accepted.extend((desk,x,y) for x,y in rows)
            client.desk_limit=None
            client.generate_content(contents="overview")
        total=body+sum(len(s.split()) for s in desks)
        self.assertGreaterEqual(total,MIN_EPISODE_WORDS)
        self.assertLessEqual(total,MAX_EPISODE_WORDS)
        self.assertLess(client.calls,55)
        print(f"Simulated exact live failure: completed all five desks, {total} words, {client.calls}/55 calls")

    def test_request_reserve_stops_before_global_cap(self):
        p=load_pipeline()
        sdk=Mock()
        client=p.PacedGemini(sdk,max_calls=55)
        client.calls=45
        client.desk_limit=47
        with patch.object(p.time,"sleep"):
            client.generate_content(contents="one")
            client.generate_content(contents="two")
            with self.assertRaises(p.DeskBudgetReached):
                client.generate_content(contents="three")
            self.assertEqual(client.calls,47)
            client.desk_limit=None
            client.generate_content(contents="deep")
        self.assertEqual(client.calls,48)

    def test_alternates_use_dynamic_length_and_review_batches(self):
        p=load_pipeline()
        desk=list(p.SECTIONS)[0]
        sources={f"S{i:03}":article(i,desk,i) for i in range(1,7)}
        stories=[{"sources":[sid],"alternate":i>=1} for i,sid in enumerate(sources)]
        calls=[]
        batches=[]
        def draft(c,model,section,story,evidence,target,kept):
            sid=story["sources"][0]
            calls.append((sid,target,story["max_words"]))
            n=min(target,80)
            return [{"text":words(sid.lower(),n),"sources":[sid]}]
        def review(c,m,d,rows,sources,h,a,*args):
            batches.append(len(rows))
            return [({"topic":row["sources"][0],"section":d,"sources":[sources[row["sources"][0]]["url"]]},
                     "",False) for row in rows]
        with tempfile.TemporaryDirectory() as tmp,patch.object(p,"draft_story",side_effect=draft), \
             patch.object(p,"review_saved_draft",side_effect=review):
            rows=p.draft_assigned_section(object(),["primary"],desk,500,350,stories,sources,
                                          History(),[],Path(tmp),{"attempts":[]},lambda:None,maximum=380)
        self.assertEqual(batches,[1,3,1])
        self.assertEqual(calls[-1][1:],(60,60))
        self.assertEqual(p.words_in(rows),380)


if __name__=="__main__":
    unittest.main()
