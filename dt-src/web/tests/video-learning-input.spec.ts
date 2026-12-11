import { describe, expect, it } from 'vitest';
import { videoLearningUrls } from '@/lib/video-learning-input';
describe('YouTube-only video import', () => {
  it('rejects unsupported sources without partially accepting a mixed batch', () => {
    for (const input of ['BV1B7411m7LV', 'https://b23.tv/example', 'https://youtu.be/JGeTcRfKgBo https://www.bilibili.com/video/BV1B7411m7LV']) {
      expect(videoLearningUrls(input)).toEqual({urls: [], error: 'invalid'});
    }
  });
  it('deduplicates watch and short links while retaining a start time', () => {
    expect(videoLearningUrls('https://youtu.be/JGeTcRfKgBo?t=60 https://www.youtube.com/watch?v=JGeTcRfKgBo&t=1m').urls).toEqual(['https://www.youtube.com/watch?v=JGeTcRfKgBo&t=60']);
  });
  it('accepts one YouTube video and removes unrelated playlist or tracking parameters', () => {
    expect(videoLearningUrls('https://youtu.be/abcdefghijk?t=45&list=playlist').urls).toEqual(['https://www.youtube.com/watch?v=abcdefghijk&t=45']);
    expect(videoLearningUrls('https://www.youtube.com/playlist?list=123').error).toBe('invalid');
    expect(videoLearningUrls('https://youtube.com.evil.test/watch?v=abcdefghijk').error).toBe('invalid');
  });
});
