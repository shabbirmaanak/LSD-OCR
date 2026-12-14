# Android refuses APKs whose stored (uncompressed) files are not 4-byte aligned.
import struct, sys, zipfile
bad = 0
with open(sys.argv[1], "rb") as f, zipfile.ZipFile(sys.argv[1]) as z:
    for i in z.infolist():
        if i.compress_type != zipfile.ZIP_STORED:
            continue
        f.seek(i.header_offset + 26)
        n, m = struct.unpack("<HH", f.read(4))
        off = i.header_offset + 30 + n + m
        need = 4096 if i.filename.endswith(".so") else 4
        if off % need:
            bad += 1
            print("not aligned:", i.filename)
print("alignment ok" if not bad else "ALIGNMENT PROBLEMS: %d" % bad)
sys.exit(1 if bad else 0)
