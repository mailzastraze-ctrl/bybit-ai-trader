package main

import "path/filepath"

type legacyRun struct {
	End        int64
	Digest     string
	Budget     int
	AuditShown bool
}

func rememberLegacy(root string) error {
	var old runReport
	exists, err := readSmallJSON(filepath.Join(root, "last.json"), &old)
	if err != nil || !exists || old.Version != "1.1.0" {
		return nil
	}
	data := make(map[string]legacyRun)
	if old.Budget < 1 || old.Budget > legacySpace {
		return nil
	}
	for _, x := range old.Results {
		if x.Error != "" || x.Search.Tested != old.Budget || len(x.Search.TrainingSHA256) != 64 {
			continue
		}
		data[x.Symbol] = legacyRun{End: old.Window[4], Digest: x.Search.TrainingSHA256, Budget: old.Budget, AuditShown: len(x.Findings) > 0}
	}
	if len(data) == 0 {
		return nil
	}
	return saveJSON(filepath.Join(root, "legacy-v11.json"), data)
}

func previousRuns(root string) map[string]legacyRun {
	var data map[string]legacyRun
	_, _ = readSmallJSON(filepath.Join(root, "legacy-v11.json"), &data)
	return data
}

var legacyDimensions = [10][2]int{
	{8, 5}, {6, 4}, {7, 5}, {8, 4}, {7, 4}, {6, 4}, {7, 3}, {7, 4}, {7, 5}, {7, 3},
}

const legacyEntries = 3456 * 4
const legacySpace = legacyEntries * 512

type legacyRule struct{ count, shift int }

// Version 1.1 selected the first N exit variants from a fixed permutation.
// Reconstructing that prefix avoids keeping millions of rejected IDs.
func oldRule(t task, budget int) legacyRule {
	e := t.e
	if budget < 1 || e.Family >= len(legacyDimensions) || e.Filter >= 6 {
		return legacyRule{}
	}
	dim := legacyDimensions[e.Family]
	if e.Period >= dim[0] || e.Level >= dim[1] {
		return legacyRule{}
	}
	var frame int
	switch t.frame {
	case 15:
		frame = 0
	case 30:
		frame = 1
	case 60:
		frame = 2
	case 120:
		frame = 3
	default:
		return legacyRule{}
	}
	base := 0
	for _, v := range legacyDimensions[:e.Family] {
		base += v[0] * v[1]
	}
	side := 0
	if e.Side < 0 {
		side = 1
	}
	i := frame*(legacyEntries/4) + ((base+e.Period*dim[1]+e.Level)*2+side)*6 + e.Filter
	n := budget / legacyEntries
	if i < budget%legacyEntries {
		n++
	}
	return legacyRule{min(n, 512), (i*127 + t.frame*13) & 511}
}

func (r legacyRule) contains(c config) bool {
	if r.count == 0 || c.Stop >= 8 || c.Target >= 8 || c.Hold >= 8 {
		return false
	}
	grid := c.Stop + 8*c.Target + 64*c.Hold
	const inverse173 = 293
	return ((grid-r.shift)*inverse173)&511 < r.count
}
