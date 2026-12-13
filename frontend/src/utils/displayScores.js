// Keep raw ranking scores intact. Only scale lists that exceed the usual range.
export function displayScores(tracks) {
  const scores = tracks.map(({ score }) => Number.isFinite(score) ? Math.max(0, score) : 0);
  const scale = Math.max(1, ...scores);
  return {
    relative: scale > 1,
    percentages: scores.map(score => Math.round((score / scale) * 100)),
  };
}
