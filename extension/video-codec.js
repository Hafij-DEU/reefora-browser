// SPDX-License-Identifier: GPL-3.0-only
// YouTube prefers AV1, which this engine can only decode with the processor. It
// has the same videos in VP9, and the graphics chip decodes that. So AV1 is not
// offered to YouTube.
(() => {
  const av1 = type => /\bav0?1\b/i.test(String(type));
  const { isTypeSupported } = MediaSource;
  MediaSource.isTypeSupported = function (type) {
    return !av1(type) && isTypeSupported.call(this, type);
  };
  const { canPlayType } = HTMLMediaElement.prototype;
  HTMLMediaElement.prototype.canPlayType = function (type) {
    return av1(type) ? "" : canPlayType.call(this, type);
  };
  const capabilities = window.MediaCapabilities?.prototype;
  const decodingInfo = capabilities?.decodingInfo;
  if (!decodingInfo) return;
  capabilities.decodingInfo = async function (config) {
    const info = await decodingInfo.call(this, config);
    return av1(config?.video?.contentType) ? { ...info, supported: false, smooth: false, powerEfficient: false } : info;
  };
})();
