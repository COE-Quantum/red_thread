const MAX_SESSIONS = 20;
const MAX_SUSPECTS = 50;
const MAX_CLUES = 100;

export function cleanDossierPins(value) {
  if (!value || typeof value !== "object" || Array.isArray(value)) return {};
  return Object.fromEntries(Object.entries(value).slice(-MAX_SESSIONS).flatMap(([sessionId, suspects]) => {
    if (!suspects || typeof suspects !== "object" || Array.isArray(suspects)) return [];
    const entries = Object.entries(suspects).slice(-MAX_SUSPECTS)
      .filter(([, clues]) => Array.isArray(clues))
      .map(([id, clues]) => [id, [...new Set(clues.filter((clue) => typeof clue === "string"))].slice(-MAX_CLUES)]);
    return [[sessionId, Object.fromEntries(entries)]];
  }));
}
