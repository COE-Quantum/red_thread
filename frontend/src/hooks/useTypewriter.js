
import { useCallback, useEffect, useRef, useState } from "react";

function useTypewriter(text = "", speed = 30, pending = false) {
  const [displayedText, setDisplayedText] = useState(() =>
    pending ? "" : text
  );

  const [skipped, setSkipped] = useState(false);
  const latestText = useRef(text);

  latestText.current = text;

  useEffect(() => {
    if (skipped) {
      setDisplayedText(text);
      return;
    }

    setDisplayedText((current) => {
      if (text.startsWith(current)) return current;
      if (current.startsWith(text)) return text;

      let commonLength = 0;

      while (
        commonLength < current.length &&
        commonLength < text.length &&
        current[commonLength] === text[commonLength]
      ) {
        commonLength++;
      }

      return text.slice(0, commonLength);
    });
  }, [text, skipped]);

  useEffect(() => {
    if (skipped) return;

    const timer = setInterval(() => {
      const target = latestText.current;

      setDisplayedText((current) => {
        if (current === target) return current;

        let base = current;

        if (!target.startsWith(current)) {
          if (current.startsWith(target)) return target;

          let commonLength = 0;

          while (
            commonLength < current.length &&
            commonLength < target.length &&
            current[commonLength] === target[commonLength]
          ) {
            commonLength++;
          }

          base = target.slice(0, commonLength);
        }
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
  }, [speed, pending, skipped]);

  const skip = useCallback(() => {
    setSkipped(true);
    setDisplayedText(latestText.current);
  }, []);

  const visibleText = skipped ? text : displayedText;
  const isTyping = !skipped && displayedText !== text;

  return { displayedText: visibleText, isTyping, skip };
}

export default useTypewriter;
