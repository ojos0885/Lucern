import test from 'node:test';
import assert from 'node:assert/strict';
import {
  DOMESTIC_DIRECT_BYPASS_RULES,
  cleanBrowserInputUrl,
  externalHttpsUrl,
  isBlockedShortsUrl,
  isDomesticLearningUrl,
  isForbiddenLoopbackOrMetadataHost,
  isP2pMcdnUrl,
  learningSite,
  normalizeCampusIntranetOrigin,
  normalizeTrustedSiteHost,
  publicRequest,
  selectedVideo,
  stripSensitiveQueryParams,
  clipBounds,
  clipCaptureRect,
} from '../src/learning-browser-policy.mjs';

test('browser keeps navigation on supported HTTPS sites, including YouTube & Bilibili sign-in', () => {
  for (const url of [
    'https://www.youtube.com/',
    'https://accounts.google.com/ServiceLogin',
    'https://www.bilibili.com/',
    'https://search.bilibili.com/all?keyword=高等数学',
    'https://space.bilibili.com/66607740',
    'https://passport.bilibili.com/login',
    'https://b23.tv/test',
  ]) {
    assert.equal(learningSite(url), new URL(url).toString());
  }
  for (const url of [
    'https://live.bilibili.com/12345',
    'http://www.youtube.com/',
    'https://youtube.com.evil.test/',
    'https://evil.test/?youtube.com',
    'file:///C:/secret',
    'javascript:alert(1)',
    'https://u:p@youtube.com/',
    'https://youtube.com:8080/',
    'https://127.0.0.1/',
  ]) {
    assert.equal(learningSite(url), null, url);
  }
});

test('share tokens and bare BV IDs are cleaned into canonical Bilibili URLs', () => {
  assert.equal(
    cleanBrowserInputUrl('【宋浩老师高数上】 https://b23.tv/abc1234'),
    'https://b23.tv/abc1234',
  );
  assert.equal(
    cleanBrowserInputUrl('BV12U4y1V7xH'),
    'https://www.bilibili.com/video/BV12U4y1V7xH/',
  );
  assert.equal(isDomesticLearningUrl('https://www.bilibili.com/video/BV12U4y1V7xH/'), true);
  assert.equal(isDomesticLearningUrl('https://www.youtube.com/watch?v=JGeTcRfKgBo'), false);
  assert.equal(isP2pMcdnUrl('https://xy123.mcdn.bilivideo.cn:4483/upgcxcode/a.m4s'), true);
  assert.equal(isP2pMcdnUrl('https://upos-sz-mirrorcos.bilivideo.com/upgcxcode/a.m4s'), false);
  assert.match(DOMESTIC_DIRECT_BYPASS_RULES, /\*\.bilibili\.com/);
  assert.match(DOMESTIC_DIRECT_BYPASS_RULES, /\*\.bilivideo\.com/);
});

test('shorts URLs are identified and blocked when allowShorts is false', () => {
  assert.equal(isBlockedShortsUrl('https://www.youtube.com/shorts/JGeTcRfKgBo'), true);
  assert.equal(isBlockedShortsUrl('https://m.youtube.com/shorts'), true);
  assert.equal(isBlockedShortsUrl('https://www.youtube.com/watch?v=JGeTcRfKgBo'), false);
  assert.equal(learningSite('https://www.youtube.com/shorts/JGeTcRfKgBo', { allowShorts: false }), null);
  assert.equal(
    learningSite('https://www.youtube.com/shorts/JGeTcRfKgBo', { allowShorts: true }),
    'https://www.youtube.com/shorts/JGeTcRfKgBo',
  );
});

test('video capture selects one episode for YouTube & Bilibili, removes tracking, bounds timestamp', () => {
  assert.deepEqual(selectedVideo('https://www.youtube.com/live/JGeTcRfKgBo?list=abc', 126.7), {
    url: 'https://www.youtube.com/watch?v=JGeTcRfKgBo',
    seconds: 126,
  });
  assert.deepEqual(selectedVideo('https://youtu.be/dQw4w9WgXcQ?list=secret', NaN), {
    url: 'https://www.youtube.com/watch?v=dQw4w9WgXcQ',
    seconds: 0,
  });
  assert.deepEqual(selectedVideo('https://www.bilibili.com/video/BV12U4y1V7xH?p=3&spm_id_from=333', 95.8), {
    provider: 'bilibili',
    bvid: 'BV12U4y1V7xH',
    episode: 3,
    url: 'https://www.bilibili.com/video/BV12U4y1V7xH/?p=3',
    seconds: 95,
  });
  assert.equal(selectedVideo('https://www.youtube.com/results?search_query=course'), null);
  assert.equal(selectedVideo('https://accounts.google.com/watch?v=dQw4w9WgXcQ'), null);
});

test('web content cannot request loopback, private network or local files', () => {
  for (const url of [
    'http://127.0.0.1:8001/',
    'https://10.0.0.1/',
    'https://[::1]/',
    'https://[fe80::1]/',
    'https://192.168.1.1/',
    'https://localhost/',
    'https://intranet/',
    'file:///c:/secret',
  ]) {
    assert.equal(publicRequest(url), false, url);
  }
  assert.equal(publicRequest('https://i.ytimg.com/thumbnail.jpg'), true);
});

test('authenticated domestic lecture platforms (MOOC, Baidu/Quark Netdisk, XuetangX, Chaoxing) are supported safely', () => {
  for (const [url, expectedProvider] of [
    ['https://www.icourse163.org/learn/BIT-268001?tid=1450316449', 'mooc'],
    ['https://pan.baidu.com/s/1abcDEF234', 'baidu_pan'],
    ['https://pan.quark.cn/s/abcdef123456', 'quark_pan'],
    ['https://www.xuetangx.com/learn/THU08091000252', 'xuetangx'],
    ['https://mooc1.chaoxing.com/mycourse/studentstudy?chapterId=1', 'chaoxing'],
  ]) {
    assert.equal(learningSite(url), url);
    assert.equal(isDomesticLearningUrl(url), true);
    const picked = selectedVideo(url, 42.9);
    assert.equal(picked?.provider, expectedProvider);
    assert.equal(picked?.seconds, 42);
  }

  // Sign-in pages stay navigable inside the view but do not trigger selectedVideo capture
  for (const authUrl of [
    'https://passport.baidu.com/v2/?login',
    'https://reg.163.com/logins.jsp',
    'https://uac.quark.cn/login',
  ]) {
    assert.equal(learningSite(authUrl), authUrl);
    assert.equal(selectedVideo(authUrl, 0), null);
  }

  // Spoofed/insecure hosts remain strictly blocked
  for (const bad of [
    'http://pan.baidu.com/s/123',
    'https://pan.baidu.com.evil.test/s/123',
    'https://icourse163.org.evil.test/',
  ]) {
    assert.equal(learningSite(bad), null, bad);
  }
  assert.match(DOMESTIC_DIRECT_BYPASS_RULES, /icourse163\.org/);
  assert.match(DOMESTIC_DIRECT_BYPASS_RULES, /pan\.baidu\.com/);
  assert.match(DOMESTIC_DIRECT_BYPASS_RULES, /pan\.quark\.cn/);
});

test('view bounds clip to the app and hide invalid or collapsed rectangles', () => {
  assert.deepEqual(clipBounds({ x: 100, y: 80, width: 500, height: 500 }, { width: 400, height: 400 }), {
    x: 100,
    y: 80,
    width: 300,
    height: 320,
  });
  assert.equal(clipBounds(null, { width: 400, height: 400 }), null);
  assert.equal(clipBounds({ x: NaN, y: 0, width: 300, height: 300 }, { width: 400, height: 400 }), null);
  assert.equal(clipBounds({ x: 0, y: 0, width: 1, height: 300 }, { width: 400, height: 400 }), null);
});

test('system browser accepts only public HTTPS domains', () => {
  assert.equal(externalHttpsUrl('https://cloud.siliconflow.cn/account/ak'), 'https://cloud.siliconflow.cn/account/ak');
  for (const url of ['http://example.org', 'file:///help', 'https://localhost.', 'https://127.0.0.1', 'https://staff.local.']) {
    assert.equal(externalHttpsUrl(url), null);
  }
});

test('V2-P0 supports Coursera/edX/Yuketang/OCW/Open163/SmartEdu, strips volatile query secrets, and clamps capturePage to view-relative (0,0)', () => {
  for (const [url, expectedProvider, domestic] of [
    ['https://www.coursera.org/learn/machine-learning/lecture/abc?token=secret123', 'coursera', false],
    ['https://learning.edx.org/course/course-v1:MITx/home?sign=xyz', 'edx', false],
    ['https://www.yuketang.cn/v2/web/studentCards/123?ticket=st-99', 'yuketang', true],
    ['https://ocw.mit.edu/courses/18-06-linear-algebra/', 'ocw', false],
    ['https://open.163.com/newview/movie/free?pid=A1&token=leak', 'open163', true],
    ['https://basic.smartedu.cn/syncClassroom/classActivity?activityId=42&timestamp=170000', 'smartedu', true],
  ]) {
    assert.equal(learningSite(url), url);
    assert.equal(isDomesticLearningUrl(url), domestic, url);
    const picked = selectedVideo(url, 75.4);
    assert.equal(picked?.provider, expectedProvider);
    assert.doesNotMatch(picked?.url || '', /(?:token|sign|ticket|timestamp)=/i);
  }

  assert.equal(
    stripSensitiveQueryParams('https://www.icourse163.org/learn/BIT-1?tid=123&sign=abc&timestamp=999&SESSDATA=secret'),
    'https://www.icourse163.org/learn/BIT-1?tid=123',
  );

  // T-08: view-relative (0,0) DIP clamping ignores viewBounds.x/y
  assert.deepEqual(
    clipCaptureRect({ x: 10, y: 20, width: 400, height: 225 }, { x: 240, y: 80, width: 800, height: 600 }, 1.5),
    { x: 15, y: 30, width: 600, height: 338 },
  );
  assert.equal(clipCaptureRect({ x: 0, y: 0, width: 40, height: 40 }, { width: 800, height: 600 }, 1), null);
});

test('D-VID-2 & D-VID-2b trusted sites and Campus Intranet exact host:port exemption permanently ban loopback and cloud metadata', () => {
  assert.equal(normalizeTrustedSiteHost('https://lectures.tsinghua.edu.cn/course/1'), 'lectures.tsinghua.edu.cn');
  assert.equal(normalizeTrustedSiteHost('https://bit.ly/abc'), null);
  assert.equal(normalizeTrustedSiteHost('*.edu.cn'), null);

  const trustedSites = [{ host: 'lectures.tsinghua.edu.cn', routing: 'auto' }];
  assert.equal(
    learningSite('https://lectures.tsinghua.edu.cn/watch/1', { trustedSites }),
    'https://lectures.tsinghua.edu.cn/watch/1',
  );
  assert.equal(isDomesticLearningUrl('https://lectures.tsinghua.edu.cn/watch/1', { trustedSites }), true);
  assert.equal(selectedVideo('https://lectures.tsinghua.edu.cn/watch/1?token=abc', 12, { trustedSites })?.provider, 'trusted');

  // Campus Intranet exact host:port exemption
  const campus = normalizeCampusIntranetOrigin('http://10.12.34.56:8088/play');
  assert.deepEqual(campus, { origin: 'http://10.12.34.56:8088', protocol: 'http:', host: '10.12.34.56', port: 8088 });
  assert.equal(
    learningSite('http://10.12.34.56:8088/course/3', { campusIntranetSites: [campus] }),
    'http://10.12.34.56:8088/course/3',
  );
  // Different port on same IP is NOT exempted
  assert.equal(learningSite('http://10.12.34.56:9000/course/3', { campusIntranetSites: [campus] }), null);

  // Permanently forbidden loopback & cloud metadata hosts even under Campus Intranet Exemption
  for (const forbidden of [
    'http://127.0.0.1:8001/',
    'http://localhost:3782/',
    'http://[::1]:8080/',
    'http://169.254.169.254/latest/meta-data/',
    'http://0.0.0.0:8080/',
  ]) {
    assert.equal(normalizeCampusIntranetOrigin(forbidden), null, forbidden);
    assert.equal(isForbiddenLoopbackOrMetadataHost(new URL(forbidden).hostname), true, forbidden);
  }
});
