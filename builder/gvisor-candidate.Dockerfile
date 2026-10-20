# Copyright (c) 2026 Ant Group Corporation.
# SPDX-License-Identifier: Apache-2.0

# Local integration-only overlay. Production builds consume sandboxd's manifest.
# Supply a complete archive as the named gvisor-candidate build context.
ARG AKERNEL_CANDIDATE_BASE_IMAGE
FROM ubuntu:24.04 AS candidate-verifier
ARG AKERNEL_APT_UBUNTU_MIRROR
COPY builder/scripts/configure-apt-mirror.sh /configure-apt-mirror.sh
RUN sh /configure-apt-mirror.sh && apt-get update && \
    apt-get install -y --no-install-recommends bzip2 binutils
ARG TARGETARCH
ARG GVISOR_CANDIDATE_SHA512
ARG GVISOR_CANDIDATE_REVISION
COPY src/sandboxd/third_party/install-gvisor.sh /usr/local/libexec/install-gvisor-candidate.sh
COPY builder/scripts/verify-elf-arch.sh /usr/local/libexec/verify-elf-arch.sh
RUN --mount=type=bind,from=gvisor-candidate,target=/candidate,readonly \
    set -eu; \
    test -n "${GVISOR_CANDIDATE_REVISION}"; \
    case "${TARGETARCH}" in amd64|arm64) ;; *) exit 1 ;; esac; \
    bash /usr/local/libexec/install-gvisor-candidate.sh \
      "/candidate/gvisor-${TARGETARCH}.tar.bz2" \
      "${GVISOR_CANDIDATE_SHA512}" /verified; \
    for binary in runsc containerd-shim-runsc-v1 \
      gvisor-bin/checkpointgofer gvisor-bin/gvisor-sentry-prewarmer \
      gvisor-bin/gvisor_sentry gvisor-bin/runsc-metric-server; do \
      sh /usr/local/libexec/verify-elf-arch.sh "/verified/${binary}" "${TARGETARCH}"; \
    done; \
    /verified/runsc --version

FROM ${AKERNEL_CANDIDATE_BASE_IMAGE}
ARG GVISOR_CANDIDATE_SHA512
ARG GVISOR_CANDIDATE_REVISION
COPY --from=candidate-verifier /verified/ /usr/local/bin/
LABEL org.akernel.gvisor.release="unpublished-candidate" \
      org.akernel.gvisor.archive.sha512="${GVISOR_CANDIDATE_SHA512}" \
      org.akernel.gvisor.revision="${GVISOR_CANDIDATE_REVISION}"
