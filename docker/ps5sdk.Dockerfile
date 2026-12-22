# PS5 payload SDK image with C++ (libc++): builds the AMPR emulator, the menu and every payload.
# Public pieces only: Ubuntu 24.04, LLVM/clang 18, ps5-payload-sdk v0.42 (the version our builds use).
#   docker build -t vimod-ps5sdk:0.42 -f docker/ps5sdk.Dockerfile docker
FROM ubuntu:24.04
ARG SDK_VERSION=v0.42
RUN apt-get update -qq \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends \
      clang-18 lld-18 llvm-18 make cmake git wget unzip ca-certificates python3 pkg-config file xxd \
 && rm -rf /var/lib/apt/lists/* \
 && ln -sf /usr/bin/clang-18 /usr/bin/clang && ln -sf /usr/bin/clang++-18 /usr/bin/clang++ \
 && ln -sf /usr/bin/ld.lld-18 /usr/bin/ld.lld && ln -sf /usr/bin/llvm-config-18 /usr/bin/llvm-config
RUN wget -q -O /tmp/sdk.zip https://github.com/ps5-payload-dev/sdk/releases/download/${SDK_VERSION}/ps5-payload-sdk.zip \
 && unzip -q /tmp/sdk.zip -d /opt && rm /tmp/sdk.zip
ENV PS5_PAYLOAD_SDK=/opt/ps5-payload-sdk
RUN ls $PS5_PAYLOAD_SDK/toolchain/prospero.mk && echo '#include <vector>' | clang++ -x c++ -fsyntax-only -
