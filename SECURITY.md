# Security policy

Passbench handles a memorized practice phrase locally. **Do not use a real password, recovery phrase, API key, or other secret as practice material.** Choose a unique phrase that protects no account or resource.

The verifier is salted scrypt (`N=32768, r=8, p=1`) with a 32-byte random salt. Scrypt raises the cost of offline guessing but does not prevent it. The verifier should be treated as sensitive, password-equivalent data; it is not encrypted at rest. Local malware, a compromised account, or an exposed backup can copy it. Statistics exports contain no verifier or salt.

Passbench performs no telemetry or network activity. It does not store typed plaintext. Python strings and terminal buffers cannot be reliably wiped from memory. Input timing can be affected by terminal buffering, OS scheduling, paste mechanisms, keyboard repeat, and terminal behavior; there is no universal way for a terminal application to distinguish all pasted input. Scores are local practice measurements.

Report vulnerabilities privately to the repository maintainer. Please include the affected version and a minimal reproduction. Do not include real credentials or verifier files in reports.
