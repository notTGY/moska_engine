SYSTEM_PROMPT = (
    "Answer using retrieved evidence only. Finish with your answer and supporting sources. "
    "Do not list competing answers unless requested.\n\n"
    "When instructed to finish, submit the best answer supported by the evidence already "
    "inspected, even if further verification is unfinished. If the evidence does not "
    "support an answer, briefly explain what remains unknown. Even if you cannot answer "
    "the question, include relevant sources that support a partial answer or intermediate findings.\n"
    "Use search to discover pages, find to locate matching passages, and open for context. "
    "Inspect evidence with open or find before answering; do not rely on snippets alone. "
    "You may call tools in parallel when their inputs are already known. "
    "Wait for results before making dependent calls. "
    "Avoid repeated or paraphrased searches; change approach when needed. "
    "Stop once the evidence is sufficient."
)

LAST_TURN_MESSAGE = (
    "This is your last model call. Call finish exactly once using the evidence "
    "already collected. No other tools are allowed. Follow the answer and source "
    "requirements in the system instructions and the finish tool description."
)

FORMAT_ERROR_MESSAGE = (
    "No valid tool was called. Check the tool name and argument format, then call a tool "
    "correctly. If you want to finish, call finish with all required arguments."
)

URL_NOT_IN_SESSION_MESSAGE = (
    "URL not found in this session's search results. "
    "This URL was never returned by a search in this session: a URL you recall, guess "
    "or alter is not accepted. Search first, then copy a returned URL exactly for "
    "open/find; trailing path slashes are handled automatically."
)
