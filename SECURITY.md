# Security and privacy

## Report a vulnerability

Contact the deployment operator privately. Provide affected component and version, observed behavior, impact, and any relevant logs with personal data and tokens removed.

## Trust boundaries

| Boundary | Controls |
| --- | --- |
| Browser to ingress and API | TLS at ingress when configured, same-origin API, secure production cookies, Origin checks, security headers, request and queue limits |
| API to persistent state | Ownership checks for each private object, parameterized SQL, hashed session and email tokens, scrypt password hashing, verified administrator address |
| Worker to conversion process | Random staging directory, dedicated process group, CPU, virtual memory and output-size limits, staged inputs, Linux Landlock filesystem restrictions and TCP restrictions when available |
| Stored output to browser | Session and expiry checks, attachment disposition, octet-stream for individual outputs, private storage, deletion and retention |
| Application to email | Operator-configured SMTP, one-time verification and reset tokens, fragment-based links kept out of request paths |
| API to external services | No uploaded files are sent to third-party services. Local malware scanning fails closed when enabled and unavailable. |

## Deployment findings

- Require the Linux sandbox in a public deployment. The worker network should remain internal. Local development can fall back when the kernel lacks the necessary Landlock ABI.
- Configure HTTPS and secure cookies, a persistent installation volume, an operator-controlled verified admin address, and authenticated SMTP when offering email verification or reset.
- The worker process has access to the shared storage volume. The child sandbox is an additional isolation layer. Maintain current converter packages and a patched Linux kernel.
- Input and output bytes are stored on the deployment volume. Set encryption and backup policy at the storage layer. Backup retention is an operator decision.
- Normal administration exposes job statistics and account identifiers. File access still requires ownership.
- The initial archive adapters impose extraction limits and reject unsafe member types and paths. See the format matrix for exposed operations and the test report for exercised cases.

## Additional format readers

RAR and 7z are read through libarchive within the worker. The implementation checks member paths and types and caps the expanded byte count before repacking entries. Legacy Office files go through compound-file inspection and the isolated LibreOffice profile with macros disabled. Calibre only receives inputs that pass the MOBI header and encryption checks. HEIF decoding retains the existing worker memory and pixel limits.
