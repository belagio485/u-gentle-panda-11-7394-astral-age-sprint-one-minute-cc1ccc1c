#!/usr/bin/env python3
"""Astral Age Sprint entry point (make.fun sandbox, Python 3.13, stdlib only).

The pilot video (video.mp4) was made beforehand by generate_video.py in
this repository. Its sheet of 8 stills (keyframes.jpg) is committed next to
this file. This program just hands that sheet to the judge: it copies
keyframes.jpg to /output/entry.png and prints the path.
"""
import os
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "keyframes.jpg")
OUT_DIR = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
OUT = os.path.join(OUT_DIR, "entry.png")

os.makedirs(OUT_DIR, exist_ok=True)
if not os.path.isfile(SRC):
    raise SystemExit(f"missing sheet: {SRC} (run generate_video.py first)")
shutil.copyfile(SRC, OUT)
print(OUT)
