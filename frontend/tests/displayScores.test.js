import assert from 'node:assert/strict';
import test from 'node:test';
import { displayScores } from '../src/utils/displayScores.js';

test('keeps ordinary percentage scores unchanged', () => {
  const tracks = [0.834, 0, 1].map(score => ({ score }));
  assert.deepEqual(displayScores(tracks), { relative: false, percentages: [83, 0, 100] });
});

test('scales the entire list without mutating scores or changing track order', () => {
  const tracks = Object.freeze([1.1, 1.25, 0.75].map(score => Object.freeze({ score })));
  assert.deepEqual(displayScores(tracks), { relative: true, percentages: [88, 100, 60] });
});

test('handles empty lists, negative feedback and missing or invalid scores', () => {
  assert.deepEqual(displayScores([]), { relative: false, percentages: [] });
  const tracks = [-0.3, undefined, NaN, Infinity, 0.9].map(score => ({ score }));
  assert.deepEqual(displayScores(tracks).percentages, [0, 0, 0, 0, 90]);
});
