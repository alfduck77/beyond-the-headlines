"""Deep Dive regressions: evidence-backed angles, individual targets and bounded repair."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock,patch
from test_story_recovery import load_pipeline
from test_episode_budget import words
from editorial import History,paragraph_digest,numbered_passages


def source(i):
    # Six distinct numbered body blocks with enough distinct terms to qualify.
    body=" ".join(f"token{i}x{n}" for n in range(180))
    return {"id":f"S{i:03}","title":f"Title {i}", "summary":f"Summary {i}",
            "body":body, "publisher":f"Publisher {i}","url":f"https://example.test/{i}",
            "published":"2026-12-18"}


class DeepQualificationTests(unittest.TestCase):
    def setUp(self):
        self.p=load_pipeline()
        self.sources={f"S{i:03}":source(i) for i in range(1,7)}
        self.packets=[{"angle":f"Independent aspect {i}","passages":[f"S{i:03}:3",f"S{i:03}:4"]}
                      for i in range(1,7)]

    def test_reject_three_angle_shortfall_and_reused_evidence(self):
        p=self.p
        with self.assertRaisesRegex(ValueError,"five or six"):
            p.qualify_angle_packets(self.packets[:3],self.sources)
        with self.assertRaisesRegex(ValueError,"distinct substantive"):
            p.qualify_angle_packets([{**r,"passages":["S001:3","S001:4"]} for r in self.packets],self.sources)
        with self.assertRaisesRegex(ValueError,"Invalid"):
            p.qualify_angle_packets([{**self.packets[0],"passages":["S999:3","S001:4"]}]+self.packets[1:],self.sources)
        self.assertEqual(p.qualify_angle_packets(self.packets,self.sources),self.packets)

    def test_target_750_in_batches_and_rewrite_short_angle_only(self):
        p=self.p
        story={"sources":list(self.sources),"event":"subject|action|detail","blurb":"A development",
               "angles":["old short angle"],"alternate":False}
        calls=[]
        client=p.PacedGemini(Mock(),max_calls=18)
        def qualify(c,model,story,sources):
            c.generate_content(contents="qualify")
            return self.packets
        def draft(c,model,section,story,sources,target,kept):
            c.generate_content(contents="draft")
            calls.append(story["angle_indices"])
            rows=[]
            for n in story["angle_indices"]:
                self.assertEqual(story["angle_targets"][str(n)],125)
                length=70 if n==1 and len(calls)==1 else 125
                rows.append({"text":words(f"angle{n}",length),"sources":[f"S{n:03}"],
                             "assignment":{"angle":n,"event":story["event"]}})
            return rows
        def review(c,model,desk,rows,sources,h,accepted,*args):
            c.generate_content(contents="review")
            return [({"section":desk,"topic":f"Angle {p['assignment']['angle']}",
                      "angle":p["assignment"]["angle"],"event":story["event"],
                      "sources":[sources[i]["url"] for i in p["sources"]],
                      "paragraph_sha256":paragraph_digest(p["text"])}, "",False) for p in rows]
        report={"attempts":[]}
        with tempfile.TemporaryDirectory() as tmp,patch.object(p.time,"sleep"),\
             patch.object(p,"qualify_deep_candidate",side_effect=qualify),\
             patch.object(p,"draft_story",side_effect=draft),patch.object(p,"review_saved_draft",side_effect=review):
            result,selected=p.draft_qualified_deep(client,["a","b"],[story],self.sources,History(),[],Path(tmp),
                                                  report,lambda:None,750,660,810)
            self.assertEqual(calls,[[1,2,3],[4,5,6],[1]])
            self.assertEqual(p.words_in(result),750)
            self.assertEqual(len(selected["angles"]),6)
            self.assertEqual(client.calls,7)
            self.assertEqual(report["deep_short_angles"][0]["words"],70)
            # Same exact approved work is reused without further model calls.
            again,_=p.draft_qualified_deep(client,["a","b"],[story],self.sources,History(),[],Path(tmp),
                                          report,lambda:None,750,660,810)
            self.assertEqual(p.words_in(again),750)
            self.assertEqual(client.calls,7)


if __name__=="__main__":
    unittest.main()
