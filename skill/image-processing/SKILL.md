---
name: image-processing
description: Use when adding image conversion, compression, resize, crop, rotation, metadata handling, background removal, or image-to-PDF processing in ConvertHub.
---

# Image Processing

## Implementation

Use Pillow decoder identification and encoder availability to build the image registry. Apply EXIF orientation before geometry operations. Define the output behavior for alpha, animation, ICC profiles, and multipage input. A JPEG conversion should explicitly composite transparency onto a documented background. Expose codec quality only where the encoder actually supports it.

## Security

Limit decoded pixels and frames before processing, including cumulative limits for animation. Parse SVG in an isolated renderer with external resources and scripting disabled. For metadata removal, encode without inherited EXIF, XMP, GPS, or comments and check the destination format's ancillary chunks.

## Verification

Reopen a transparent sample, an EXIF-rotated sample, and an animated sample in each affected path. Assert format, dimensions, orientation, alpha or background, and frame behavior. Inspect stripped files with a metadata reader.
