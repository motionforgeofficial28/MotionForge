# Security policy

MotionForge accepts user-authored HTML and runs it in a headless browser. Treat every submitted document and soundtrack as untrusted input.

- Keep the render API private to localhost and publish it only through the intended Tailscale Funnel endpoint.
- Keep Cloudflare Turnstile required for any public Funnel deployment.
- Do not mount the Docker socket, host files, secrets, or SSH material into the container.
- Do not enable remote HTTP, WebSocket, or file access inside the render browser without a separate security review.
- Keep dependencies and the host operating system updated.
- Report vulnerabilities privately to the repository owner rather than posting exploit details publicly.
