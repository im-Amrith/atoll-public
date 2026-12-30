/** Questions that the demo offers, each with a choice that its answer must name. backend/tests/test_demo.py asks them all without the model, eval/demo.py with it. */
export const QUESTIONS = [
  ["Why did we choose MongoDB?", "MongoDB"],
  ["What is our refund time?", "14 days"],
  ["Which payments tool do we use?", "Stripe"],
  ["What did we decide last week?", "Stripe"]
] as const
