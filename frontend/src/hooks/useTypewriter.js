
import { useCallback, useEffect, useRef, useState } from "react";

// The part both texts share from the start: what can stay on screen when a reply is replaced.
function commonStart(a, b) {
  let length = 0;
  while (length < a.length && length < b.length && a[length] === b[length]) length++;
  return b.slice(0, length);
}

function useTypewriter(text = "", speed = 30, pending = false) {
  const [displayedText, setDisplayedText] = useState(() =>
    pending ? "" : text
  );

  const [skipped, setSkipped] = useState(false);
  const latestText = useRef(text);
  const isTyping = !skipped && displayedText !== text;

  latestText.current = text;

  useEffect(() => {
    if (skipped) {
      setDisplayedText(text);
      return;
    }

    setDisplayedText((current) => commonStart(current, text));
  }, [text, skipped]);

  // Runs only while there is text left to show, so finished replies cost nothing.
  useEffect(() => {
    if (!isTyping) return;

    const timer = setInterval(() => {
      const target = latestText.current;

      setDisplayedText((current) => {
        if (current === target) return current;

        const base = commonStart(current, target);
        if (!pending) {
          return target;
        }
        const remaining = target.length - base.length;
        const step = Math.max(5, Math.ceil(remaining / 15));
        return target.slice(
          0,
          Math.min(target.length, base.length + step)
        );
      });
    }, speed);

    return () => clearInterval(timer);
  }, [speed, pending, isTyping]);

  const skip = useCallback(() => {
    setSkipped(true);
    setDisplayedText(latestText.current);
  }, []);

  const visibleText = skipped ? text : displayedText;

  return { displayedText: visibleText, isTyping, skip };
}

export default useTypewriter;
