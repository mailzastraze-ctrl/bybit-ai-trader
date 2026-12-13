package main

import "testing"

func TestAuditOutcomes(t *testing.T) {
	for _, tc := range []struct {
		name string
		row  finding
		want string
	}{
		{"statistical gate only", finding{Reasons: []string{significanceFailure}}, "forward"},
		{"profit factor and significance", finding{Reasons: []string{"PF Q4 ниже порога", significanceFailure}}, "failed"},
		{"prior exposure", finding{Reasons: []string{significanceFailure, "Этот Q4 уже просматривался в Atlas 1.1"}}, "failed"},
		{"partial year", finding{Partial: true, Reasons: []string{significanceFailure}}, "partial"},
		{"passed", finding{Passed: true}, "passed"},
		{"training", finding{Preview: true}, "training"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			row := tc.row
			row.describeOutcome(28)
			if row.Outcome != tc.want || row.Passed != tc.row.Passed {
				t.Fatalf("outcome=%q, passed=%v", row.Outcome, row.Passed)
			}
			if row.Preview && row.AuditSlots != 0 || !row.Preview && row.AuditSlots != 28 {
				t.Fatalf("slots=%d for outcome %q", row.AuditSlots, row.Outcome)
			}
		})
	}
}

func TestRestoreLegacyAuditSlots(t *testing.T) {
	root := t.TempDir()
	b := boundaries{1, 2, 3, 4, 5}
	old := finding{ID: "known", Symbol: "SOLUSDT", P: .048, AdjustedP: 1, Reasons: []string{significanceFailure}}
	newer := old
	newer.P = .05
	exam := frozenExam{End: b[4], Symbol: old.Symbol, Slots: 28, Completed: true, Finalists: []finalist{{}}, Findings: []finding{old}}
	if err := saveJSON(examPath(root, old.Symbol), &exam); err != nil {
		t.Fatal(err)
	}
	r := &runReport{Version: "2.1.0", Window: b, CorrectionSlots: 4,
		Results: []symbolResult{{Symbol: old.Symbol, Examined: true, Findings: []finding{old, newer}}}}
	restoreAssessments(root, r)
	rows := r.Results[0].Findings
	if rows[0].Outcome != "forward" || rows[0].AuditSlots != 28 || rows[0].AdjustedP != 1 || rows[0].Passed {
		t.Fatalf("stored exam did not restore its known budget: %+v", rows[0])
	}
	if rows[1].Outcome != "forward" || rows[1].AuditSlots != 0 {
		t.Fatalf("unmatched audit received an invented budget: %+v", rows[1])
	}
}
