package main

import (
	"context"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"reflect"
	"strings"
	"sync"
	"testing"
)

func validEntry() ManifestEntry {
	return ManifestEntry{
		Device:            "jetson-agx-orin",
		Version:           "0.15.1-nightly",
		Storage:           "emmc",
		Nightly:           true,
		Stability:         "stable",
		FilePath:          "images/jetson-agx-orin/0.15.1-nightly/wendyos-image.tegraflash.tar.gz",
		FileSize:          2971666096,
		FileChecksum:      "21f44094492a79d77b0e4ee248eafc9a11b819470e7eb6459ada5ab018328827",
		OTAUpdatePath:     "images/jetson-agx-orin/0.15.1-nightly/wendyos-image.wendy",
		OTAUpdateSize:     2889977344,
		OTAUpdateChecksum: "d04d8a8991e621bf62f4bcde5882973bd2cb2948dc841e3469874de2cdddcc66",
		SBOMPath:          "images/jetson-agx-orin/0.15.1-nightly/wendyos-image.spdx.tar.zst",
		SBOMSize:          14829056,
		SBOMChecksum:      "9f2c1e6c0b7a4d3e8f5a6b7c8d9e0f1a2b3c4d5e6f7a8b9c0d1e2f3a4b5c6d7e",
		Extensions: []ExtensionMetadata{{
			Name:          "nvidia-drivers",
			Version:       "1.0.0",
			KernelVersion: "5.15.0-tegra",
			Path:          "images/jetson-agx-orin/0.15.1-nightly/nvidia-drivers.raw",
			SHA256:        "aa11bb22cc33dd44ee55ff66aa11bb22cc33dd44ee55ff66aa11bb22cc33dd44",
			SizeBytes:     4194304,
			ModulesLoad:   []string{"nvidia", "nvidia_modeset"},
		}},
	}
}

func TestManifestEntryRoundTrip(t *testing.T) {
	path := filepath.Join(t.TempDir(), "entry.json")
	want := validEntry()

	if err := writeManifestEntry(path, want); err != nil {
		t.Fatalf("writeManifestEntry: %v", err)
	}
	got, err := readManifestEntry(path)
	if err != nil {
		t.Fatalf("readManifestEntry: %v", err)
	}
	if !reflect.DeepEqual(got, want) {
		t.Errorf("round-trip mismatch:\n got %+v\nwant %+v", got, want)
	}
}

func TestManifestEntryValidate(t *testing.T) {
	tests := []struct {
		name    string
		mutate  func(*ManifestEntry)
		wantErr string
	}{
		{"valid", func(e *ManifestEntry) {}, ""},
		{"empty device", func(e *ManifestEntry) { e.Device = "" }, "invalid device"},
		{"empty version", func(e *ManifestEntry) { e.Version = "" }, "invalid version"},
		{"version with slash", func(e *ManifestEntry) { e.Version = "0.1/../evil" }, "invalid version"},
		{"bad storage", func(e *ManifestEntry) { e.Storage = "floppy" }, "invalid storage"},
		{"bad stability", func(e *ManifestEntry) { e.Stability = "wobbly" }, "invalid stability"},
		{"empty storage ok", func(e *ManifestEntry) { e.Storage = "" }, ""},
		{"empty stability ok", func(e *ManifestEntry) { e.Stability = "" }, ""},
		{"no files", func(e *ManifestEntry) {
			e.FilePath, e.OTAUpdatePath, e.RecoveryPath = "", "", ""
			e.Extensions = nil
		}, "no files"},
		{"sbom alone is not a flashable file", func(e *ManifestEntry) {
			// An SBOM is an audit artifact, never the sole payload of an entry;
			// at least one flashable file (image/OTA/recovery) is still required.
			e.FilePath, e.OTAUpdatePath, e.RecoveryPath = "", "", ""
			e.Extensions = nil
			e.SBOMPath = "images/d/v/wendyos-image.spdx.tar.zst"
		}, "no files"},
		{"driver add-on alone is publishable", func(e *ManifestEntry) {
			// A driver add-on attaches to a version an earlier build created, so
			// it is the one payload that legitimately arrives without an image.
			e.FilePath, e.OTAUpdatePath, e.RecoveryPath = "", "", ""
			e.SBOMPath = ""
		}, ""},
		{"recovery only ok", func(e *ManifestEntry) {
			e.FilePath, e.OTAUpdatePath = "", ""
			e.RecoveryPath = "images/d/v/recovery.tar.gz"
		}, ""},
		{"flashpack only ok", func(e *ManifestEntry) {
			e.FilePath, e.OTAUpdatePath, e.RecoveryPath = "", "", ""
			e.FlashpackPath = "images/d/v/recovery.flashpack.tar.zst"
		}, ""},
	}

	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			entry := validEntry()
			tt.mutate(&entry)
			err := entry.validate()
			if tt.wantErr == "" {
				if err != nil {
					t.Errorf("validate() = %v, want nil", err)
				}
				return
			}
			if err == nil || !strings.Contains(err.Error(), tt.wantErr) {
				t.Errorf("validate() = %v, want error containing %q", err, tt.wantErr)
			}
		})
	}
}

func TestReadManifestEntryRejectsGarbage(t *testing.T) {
	path := filepath.Join(t.TempDir(), "garbage.json")
	if err := os.WriteFile(path, []byte("{not json"), 0o644); err != nil {
		t.Fatal(err)
	}
	if _, err := readManifestEntry(path); err == nil {
		t.Error("readManifestEntry accepted malformed JSON")
	}
	if _, err := readManifestEntry(filepath.Join(t.TempDir(), "missing.json")); err == nil {
		t.Error("readManifestEntry accepted a missing file")
	}
}

func TestPRPrefix(t *testing.T) {
	if got := prPrefix(0); got != "" {
		t.Fatalf("prPrefix(0) = %q, want empty", got)
	}
	if got := prPrefix(-1); got != "" {
		t.Fatalf("prPrefix(-1) = %q, want empty", got)
	}
	if got := prPrefix(123); got != "pr/123/" {
		t.Fatalf("prPrefix(123) = %q, want pr/123/", got)
	}
}

func TestManifestEntryPRRoundTrip(t *testing.T) {
	dir := t.TempDir()
	p := filepath.Join(dir, "entry.json")
	in := ManifestEntry{Device: "raspberry-pi-5", Version: "pr-123", PR: 123, FilePath: "pr/123/images/raspberry-pi-5/pr-123/x.img.gz"}
	if err := writeManifestEntry(p, in); err != nil {
		t.Fatal(err)
	}
	out, err := readManifestEntry(p)
	if err != nil {
		t.Fatal(err)
	}
	if out.PR != 123 {
		t.Fatalf("PR = %d, want 123", out.PR)
	}
}

func TestMergeExtensions(t *testing.T) {
	a := ExtensionMetadata{Name: "hello", KernelVersion: "6.12", SHA256: "aaa"}
	b := ExtensionMetadata{Name: "npu", KernelVersion: "6.12", SHA256: "bbb"}
	a2 := ExtensionMetadata{Name: "hello", KernelVersion: "6.12", SHA256: "ccc"}
	aOther := ExtensionMetadata{Name: "hello", KernelVersion: "6.6", SHA256: "ddd"}

	// Second driver must not wipe the first.
	got := mergeExtensions([]ExtensionMetadata{a}, []ExtensionMetadata{b})
	if len(got) != 2 {
		t.Fatalf("adding a sibling: got %d entries, want 2", len(got))
	}
	// Re-publishing the same (name, kernel) replaces in place.
	got = mergeExtensions(got, []ExtensionMetadata{a2})
	if len(got) != 2 || got[0].SHA256 != "ccc" {
		t.Fatalf("upsert same key: got %+v", got)
	}
	// Same name for a different kernel is a distinct entry.
	got = mergeExtensions(got, []ExtensionMetadata{aOther})
	if len(got) != 3 {
		t.Fatalf("same name new kernel: got %d entries, want 3", len(got))
	}
	// Nil existing behaves.
	if got := mergeExtensions(nil, []ExtensionMetadata{a}); len(got) != 1 {
		t.Fatalf("nil existing: got %d, want 1", len(got))
	}
}

// Dropping the devkit leaves drivers.yml unable to resolve a kernel, and
// nothing else would fail — so pin the round trip.
func TestManifestEntryDevkitRoundTrip(t *testing.T) {
	dir := t.TempDir()
	path := filepath.Join(dir, "entry.json")

	in := validEntry()
	in.Devkit = &DevkitMetadata{
		Machine:       "raspberrypi5-wendyos",
		KernelVersion: "6.18.33-v8-16k",
		Path:          "devkits/wendyos-kernel-devkit-raspberrypi5-wendyos-6.18.33-v8-16k.tar.zst",
		SHA256:        "abc123",
		SizeBytes:     98 * 1024 * 1024,
	}
	if err := writeManifestEntry(path, in); err != nil {
		t.Fatal(err)
	}
	out, err := readManifestEntry(path)
	if err != nil {
		t.Fatal(err)
	}
	if out.Devkit == nil {
		t.Fatal("devkit dropped in round trip")
	}
	if out.Devkit.KernelVersion != in.Devkit.KernelVersion {
		t.Errorf("kernel = %q, want %q", out.Devkit.KernelVersion, in.Devkit.KernelVersion)
	}
	if out.Devkit.Machine != in.Devkit.Machine {
		t.Errorf("machine = %q, want %q", out.Devkit.Machine, in.Devkit.Machine)
	}
	if out.Devkit.SizeBytes != in.Devkit.SizeBytes {
		t.Errorf("size = %d, want %d", out.Devkit.SizeBytes, in.Devkit.SizeBytes)
	}
}

// An entry with no devkit must stay absent from the JSON rather than serialise
// as null, so a device manifest is unchanged for builds that produce none.
func TestManifestEntryDevkitOmitted(t *testing.T) {
	dir := t.TempDir()
	path := filepath.Join(dir, "entry.json")

	if err := writeManifestEntry(path, validEntry()); err != nil {
		t.Fatal(err)
	}
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	if strings.Contains(string(raw), "devkit") {
		t.Errorf("devkit key present for an entry without one: %s", raw)
	}
}

// --stage-only must name exactly the object the real upload writes, so the
// signatures CI makes from the staged entry land next to the uploaded files.
func TestStagedUploadReportsTheUploadPath(t *testing.T) {
	local := filepath.Join(t.TempDir(), "img.wic.zst")
	if err := os.WriteFile(local, []byte("image"), 0o644); err != nil {
		t.Fatal(err)
	}
	got := <-stagedUploadAsync(context.Background(), nil, prPrefix(7), local, "dev", "1.2.3")
	if got.err != nil {
		t.Fatal(got.err)
	}
	want := imageObjectPath(prPrefix(7), "dev", "1.2.3", "img.wic.zst")
	if got.path != want || got.size != 5 {
		t.Fatalf("got %q (%d bytes), want %q (5 bytes)", got.path, got.size, want)
	}
	if got := <-stagedUploadAsync(context.Background(), nil, "", local+".missing", "dev", "1.2.3"); got.err == nil {
		t.Fatal("missing local file: no error")
	}
}

// The publisher's whole upload path under --stage-only must not reach the
// bucket. Runs main in a child (it parses flags and calls log.Fatal) against a
// fake GCS endpoint that records every request.
func TestStageOnlyUploadsNothing(t *testing.T) {
	const childEnv = "TEST_STAGE_ONLY_CHILD"
	if os.Getenv(childEnv) != "" {
		os.Args = append([]string{"publisher"}, strings.Split(os.Getenv(childEnv), "\n")...)
		main()
		return
	}
	var requests []string
	var mu sync.Mutex
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		mu.Lock()
		requests = append(requests, r.Method+" "+r.URL.String())
		mu.Unlock()
		http.Error(w, "no requests expected", http.StatusTeapot)
	}))
	defer server.Close()

	dir := t.TempDir()
	image := filepath.Join(dir, "img.wic.zst")
	bmap := filepath.Join(dir, "img.wic.bmap")
	entry := filepath.Join(dir, "entry.json")
	for _, f := range []string{image, bmap} {
		if err := os.WriteFile(f, []byte(filepath.Base(f)), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	args := []string{"--device", "dev", "--version", "1.2.3", "--access-token", "test-token",
		"--upload-only", "--stage-only", "--metadata-out", entry, "--file", image, "--bmap-file", bmap}
	cmd := exec.Command(os.Args[0], "-test.run=^TestStageOnlyUploadsNothing$")
	cmd.Env = append(os.Environ(), childEnv+"="+strings.Join(args, "\n"),
		"STORAGE_EMULATOR_HOST="+strings.TrimPrefix(server.URL, "http://"))
	out, err := cmd.CombinedOutput()
	if len(requests) != 0 {
		t.Fatalf("--stage-only sent %d request(s) to the bucket: %v", len(requests), requests)
	}
	if err != nil {
		t.Fatalf("publisher --stage-only failed: %v\n%s", err, out)
	}
	got, err := readManifestEntry(entry)
	if err != nil {
		t.Fatal(err)
	}
	if got.FilePath != "images/dev/1.2.3/img.wic.zst" || got.BmapPath != "images/dev/1.2.3/img.wic.bmap" {
		t.Fatalf("staged entry paths: file %q, bmap %q", got.FilePath, got.BmapPath)
	}
}

func TestManifestEntryBuiltinDriversRoundTrip(t *testing.T) {
	path := filepath.Join(t.TempDir(), "entry.json")

	in := validEntry()
	in.BuiltinDrivers = []string{"intel-be202"}
	if err := writeManifestEntry(path, in); err != nil {
		t.Fatal(err)
	}
	out, err := readManifestEntry(path)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(out.BuiltinDrivers, in.BuiltinDrivers) {
		t.Errorf("builtin_drivers = %v, want %v", out.BuiltinDrivers, in.BuiltinDrivers)
	}
}

// A missing field means "not bundled", so nil must not serialise as null.
func TestManifestEntryBuiltinDriversOmitted(t *testing.T) {
	path := filepath.Join(t.TempDir(), "entry.json")

	if err := writeManifestEntry(path, validEntry()); err != nil {
		t.Fatal(err)
	}
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	if strings.Contains(string(raw), "builtin_drivers") {
		t.Errorf("builtin_drivers key present for an entry without one: %s", raw)
	}
}

func TestMergeBuiltinDrivers(t *testing.T) {
	tests := []struct {
		name     string
		existing []string
		incoming []string
		want     []string
	}{
		{"nil incoming keeps existing", []string{"a"}, nil, []string{"a"}},
		{"incoming replaces existing", []string{"a"}, []string{"b"}, []string{"b"}},
		{"incoming onto nil", nil, []string{"b"}, []string{"b"}},
	}
	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			if got := mergeBuiltinDrivers(tc.existing, tc.incoming); !reflect.DeepEqual(got, tc.want) {
				t.Errorf("got %v, want %v", got, tc.want)
			}
		})
	}
}

func TestParseBuiltinDrivers(t *testing.T) {
	tests := []struct {
		in      string
		want    []string
		wantErr bool
	}{
		{"", nil, false},
		{" , ,", nil, false},
		{"intel-be202", []string{"intel-be202"}, false},
		{" a.b , c_d,,e-f ", []string{"a.b", "c_d", "e-f"}, false},
		{"bad name", nil, true},
		{"a,../b", nil, true},
	}
	for _, tc := range tests {
		got, err := parseBuiltinDrivers(tc.in)
		if (err != nil) != tc.wantErr {
			t.Errorf("%q: err = %v, wantErr %v", tc.in, err, tc.wantErr)
			continue
		}
		if !reflect.DeepEqual(got, tc.want) {
			t.Errorf("%q: got %v, want %v", tc.in, got, tc.want)
		}
	}
}
