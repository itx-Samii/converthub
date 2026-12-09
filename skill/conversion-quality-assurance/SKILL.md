---
name: conversion-quality-assurance
description: Use when creating conversion fixtures, verifying supported tool claims, testing the job lifecycle, or measuring file-processing reliability in ConvertHub.
---

# Conversion Quality Assurance

## Implementation

Create small synthetic fixtures that isolate predictable characteristics such as page count, media duration, image transparency, or spreadsheet values. Build a test matrix from the live catalog and the supported-format documentation. For each case, record the environment, engine version, input, requested settings, and independently observed output properties.

## Security

Use synthetic or redistribution-safe fixtures. Keep private uploads and anonymous-session credentials out of screenshots and CI artifacts. Run defensive failure scenarios in temporary storage and verify no partial file remains downloadable.

## Verification

Run unit tests for validation and conversion invariants, API tests through the queue and downloads, and Playwright for file selection, status, and download. Exercise malformed files, worker unavailability, retry, cancellation, and expiry. Record skipped tool families and environmental constraints separately from executed results.
