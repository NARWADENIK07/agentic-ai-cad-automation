# Dependency audit, 2026-12-16 (F30)

Tools: `pip-audit 2.10.1` (installed in a scratch venv outside the repo), `npm audit` (npm 10.9.9). Network was available. `--no-deps`: the requirement files are fully pinned, so the pins themselves were checked; transitive packages not listed in them were not.

## requirements.txt
```
No known vulnerabilities found
```

## requirements-vision.txt
```
No known vulnerabilities found
```

## requirements-dev.txt
```
No known vulnerabilities found
```

## requirements-knowledge.txt
```
Found 5 known vulnerabilities in 1 package
Name     Version ID              Fix Versions
-------- ------- --------------- ------------
chromadb 1.5.9   PYSEC-2026-311
chromadb 1.5.9   PYSEC-2026-311
chromadb 1.5.9   PYSEC-2026-3814
chromadb 1.5.9   PYSEC-2026-3815
chromadb 1.5.9   PYSEC-2026-3813
```

## apps/web (npm audit)
```
found 0 vulnerabilities
```
