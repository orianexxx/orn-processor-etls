# Changelog

All notable changes to this project are documented in this file. Versions follow Semantic Versioning. Entries below were compiled from the git history.

## [1.0.1] - 2025-08-14

- Changed
  - Refine Qdrant URL resolution and env alias support in embeddings 03 ETL
  - Prefer local Qdrant during E2E by default and consistently propagate URL to publisher/consumer/verify steps
  - Improve E2E readiness checks with timeout and optional insecure flag for HTTPS
- Docs
  - Clarify Qdrant env variable aliases in ETL 03 README

## [1.0.0] - 2025-08-14

First stable release of the Oriane ORN Processor ETLs.

- Added
  - End-to-end three-stage pipeline: 01 Video Cropper → 02 Video to Frames → 03 Frames to Embeddings.
  - Cross-ETL messaging via RabbitMQ queues (`video-cropper`, `video-to-frames`, `frames-to-embeddings`).
  - Qdrant integration for vector storage; automatic collection creation with configured distance and dimensions.
  - Local E2E runner and sample messages for quick validation.
  - Kubernetes manifests for Jobs/Deployments, HPA, PDB, Services, NetworkPolicies.
  - Comprehensive docs for architecture, local workflows, and queues.
- Changed
  - Standardized environment variables and queue naming across ETLs.
  - Aligned build processes and dependency management across ETLs.
- CI/Build
  - ECR push scripts with timeouts, credential checks, and helper to push all ETL images.

Commits (selection): 46ffecc, 279d887, a51f875, 0a08c89, b1d1d5a, 6e9017c, fd12004, 3bbf7e2, 2fc50aa, 34beb73

## [0.5.0] - 2025-08-14

- Added
  - ETL 01 emits next-stage messages to RabbitMQ; ETL 02 emits to embeddings queue.
  - ETL 03: Qdrant URL resolution, collections config, local JSON stats.
- Changed
  - Normalize `.env` samples and ordering across image ETLs.
  - Refactor ETLs and streamline directories.
- Docs
  - Updated queues documentation and ETL READMEs.
- CI/Build
  - Harden ECR push scripts; add helper to push all ETL images.
- Chore
  - Ignore local Qdrant storage directory.

Commits: 46ffecc, 0a08c89, 279d887, a51f875, b1d1d5a, 2fc50aa, 3bbf7e2, fd12004, 6e9017c, 34beb73

## [0.4.0] - 2025-08-13

- Added
  - Introduced ETL 03 (Frames → Embeddings).
  - Upgraded ETL 02 (Video → Frames) to align with ETL 01 design and tooling.
- Changed
  - Refactored ETL 01 `main.py`; unified Docker-based e2e test runner.
  - Synchronized Poetry/lock usage and CLI/config across ETLs.
- Fixed
  - Queue naming and `-queue` suffix issues.
  - ETL 02 list-of-dict message handler.
- Docs
  - Updated ETL 01 README.

Commits: 9745bae, 7021787, 98e0a06, 9d30c98, b0568b4, 2294051, 6295420, 8c87cb4, d80728d, 3726c13

## [0.3.0] - 2025-08-12

- Added
  - Test assets: ~30 video samples for local testing.
- Fixed
  - RabbitMQ client lifecycle (shutdown when queue empty).
  - Message handling for list-of-dict payloads.
  - Missing RabbitMQ vhost and protocol env vars.
- Changed
  - Significant refactor of `01_video-cropper` ETL.

Commits: c3b76b2, cf1d32b, 5e5ade9, 25fefc3, 11f816f

## [0.2.0] - 2025-08-11

- Added
  - Kubernetes configurations and manifests.
  - Main README and ETL-specific docs.
  - RabbitMQ connection string helper.
- Fixed
  - S3 default connection settings.

Commits: 7341b97, fcc22b0, 3fcadfa, 6cf5298, 44a9bb5

## [0.1.0] - 2025-08-08

- Added
  - RabbitMQ Docker Compose for shared queues.
  - Generic Python utils and initial devops scripts for ECR push.
  - Initial `.gitignore` and repository context files.

Commits: debe185, de00f02, 4f5b892, 482ef82, f2815b5, 35fef65

## [0.0.1] - 2025-08-06

- Added
  - Initial repository bootstrap with AWS and RabbitMQ utils.
  - Assets for local testing.

Commits: a9b7ad6, 7d7d8f9

---

Guidelines

- Keep entries user-facing and focused on behavior changes.
- Use categories: Added, Changed, Fixed, Docs, CI/Build, DevOps, Chore.
- Prefer linking to PRs/issues where applicable.
