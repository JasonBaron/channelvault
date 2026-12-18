// Aggregate NVENC measurements from docs/media-optimization.md.
export const reference = {
  '15': [
    { name: 'Workshop', saved: 2.9, quality: 94.47, passes: 1, videos: 0 },
    { name: 'Talk', saved: 9.9, quality: 94.51, passes: 0, videos: 0 },
    { name: 'Cooking', saved: 9.7, quality: 93.72, passes: 0, videos: 0 },
    { name: 'Sleep', saved: 16.1, quality: 91.18, passes: 0, videos: 0 },
    { name: 'Gaming', saved: 4.2, quality: 91.74, passes: 0, videos: 0 },
  ],
  '25': [
    { name: 'Workshop', saved: 16.4, quality: 93.32, passes: 3, videos: 1 },
    { name: 'Talk', saved: 21.5, quality: 93.49, passes: 4, videos: 0 },
    { name: 'Cooking', saved: 20.4, quality: 92.61, passes: 2, videos: 0 },
    { name: 'Sleep', saved: 29.3, quality: 89.66, passes: 2, videos: 0 },
    { name: 'Gaming', saved: 14.6, quality: 90.54, passes: 0, videos: 0 },
  ],
  '35': [
    { name: 'Workshop', saved: 25.4, quality: 92.83, passes: 3, videos: 1 },
    { name: 'Talk', saved: 30.4, quality: 92.73, passes: 1, videos: 0 },
    { name: 'Cooking', saved: 31.9, quality: 90.89, passes: 2, videos: 0 },
    { name: 'Sleep', saved: 37.8, quality: 88.12, passes: 2, videos: 0 },
    { name: 'Gaming', saved: 27.4, quality: 88.68, passes: 0, videos: 0 },
  ],
} as const;
