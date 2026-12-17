type Item = { youtube_id: string; title: string };

export function reviewedVideos(ids: string[], visible: Item[]) {
  const byId = new Map(visible.map(v => [v.youtube_id, v]));
  const unique = [...new Set(ids)];
  if (!unique.length || unique.some(id => !byId.has(id))) return [];
  return unique.map(id => ({ youtube_id: id, title: byId.get(id)!.title }));
}

// Stop on the first unconfirmed response. A network failure can mean an
// unknown outcome, so the remaining files must not be retried automatically.
export async function deleteReviewed(
  items: Item[],
  remove: (id: string) => Promise<{ status: number }>,
  done: (id: string) => void,
) {
  let deleted = 0;
  for (const item of items) {
    try {
      const response = await remove(item.youtube_id);
      if (response.status !== 204) return { deleted, failed: item };
    } catch {
      return { deleted, failed: item };
    }
    done(item.youtube_id);
    deleted++;
  }
  return { deleted, failed: null };
}

export function retentionDays(value: string) {
  const n = Number(value);
  return /^[1-9][0-9]*$/.test(value) && Number.isSafeInteger(n) && n <= 2147483647 ? n : null;
}
