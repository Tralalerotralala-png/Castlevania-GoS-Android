"""Source-independent ARM64 branch fixtures. No original game bytes."""
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
from verify_ios141_mobile_button_lifecycle import (
    METHODS, EDGES, REGISTRY_LOAD_SITES, REGISTRY_FIELD_LOAD_OPCODE,
    decode_branch, check_edges,
)

def encode_branch(site,target,kind):
    displacement=target-site
    if displacement%4 or not -(1<<27)<=displacement<(1<<27):
        raise ValueError("branch displacement out of range")
    return {"B":0x14000000,"BL":0x94000000}[kind]|((displacement//4)&0x3FFFFFF)

class MobileButtonLifecycleTests(unittest.TestCase):
    def witnesses(self):
        return {site:encode_branch(site,target,kind) for site,kind,target,_ in EDGES}

    def test_method_token_contracts_and_sites(self):
        self.assertEqual([x[0] for x in METHODS],[
            "MobileInput.SetButtonDown","MobileInput.SetButtonUp","MobileInput.SetButtonExit"])
        self.assertEqual([x[2] for x in METHODS],[0x06000ACD,0x06000ACE,0x06000ACF])
        self.assertEqual(len(EDGES),12)
        self.assertEqual(len(set(edge[0] for edge in EDGES)),12)
        self.assertEqual(len(REGISTRY_LOAD_SITES),3)
        self.assertEqual(REGISTRY_FIELD_LOAD_OPCODE,0xF9401680)

    def test_all_twelve_branches_decode_with_synthetic_words(self):
        self.assertEqual(len(check_edges(self.witnesses())),12)
        for site,kind,target,label in EDGES:
            self.assertEqual(decode_branch(site,self.witnesses()[site],kind),target,label)

    def test_wrong_helper_target_rejected(self):
        words=self.witnesses()
        site,kind,target,_=EDGES[0]
        words[site]=encode_branch(site,target+4,kind)
        with self.assertRaisesRegex(ValueError,"target mismatch"):check_edges(words)

    def test_missing_source_branch_site_rejected(self):
        words=self.witnesses()
        words.pop(EDGES[-1][0])
        with self.assertRaisesRegex(ValueError,"target mismatch"):check_edges(words)

    def test_bl_vs_tail_b_mismatch_rejected(self):
        site,kind,target,_=EDGES[-1]
        with self.assertRaisesRegex(ValueError,"wrong AArch64 branch form"):
            decode_branch(site,encode_branch(site,target,"BL"),kind)

    def test_negative_offsets_and_range_fail_closed(self):
        self.assertEqual(decode_branch(0x200000,encode_branch(0x200000,0x100000,"BL"),"BL"),0x100000)
        with self.assertRaisesRegex(ValueError,"out of range"):
            encode_branch(0,1<<29,"BL")

if __name__=="__main__":unittest.main()
