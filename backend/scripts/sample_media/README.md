# Sample media for the synthetic seed (SY-005)

Test-pattern videos that `scripts/seed_synthetic.py` stores, encrypted, as video evidence. They show
no people, only ffmpeg's built-in test sources:

| File | ffmpeg source | Length |
| --- | --- | --- |
| `test-pattern-a.mp4` | `testsrc2=size=320x240:rate=15` | 4 s |
| `test-pattern-b.mp4` | `testsrc=size=320x240:rate=15` | 3 s |

Made with ffmpeg 7.0.2 (`imageio-ffmpeg==0.6.0`):

    ffmpeg -f lavfi -i "testsrc2=size=320x240:rate=15:duration=4" -c:v libx264 -preset veryslow -crf 30 \
           -profile:v baseline -pix_fmt yuv420p -movflags +faststart -an -map_metadata -1 test-pattern-a.mp4

The seed draws its images itself (colour bars, `test_pattern_png`), so there are no image files here.
