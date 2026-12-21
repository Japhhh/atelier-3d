// What the AI on the other end is called: "Claude", "Codex", or "your assistant" when Studio
// hasn't been told. The server says (studio.py --as, in api/session); nothing else here names one.
//   ai("Ask {ai} for it. {Ai} answers.")   the sentence with the name in it ({Ai} starts a sentence)
// Text that's already on the page when the name arrives carries its sentence in data-ai, and
// setAssistant fills it in again.
let name = null;

export const ai = (sentence) => sentence.replaceAll("{ai}", name || "your assistant").replaceAll("{Ai}", name || "Your assistant");

export function setAssistant(called) {
  name = called || null;
  document.querySelectorAll("[data-ai]").forEach((e) => { e.textContent = ai(e.dataset.ai); });
}
