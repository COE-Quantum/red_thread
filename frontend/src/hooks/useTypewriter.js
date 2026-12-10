
import { useEffect, useRef, useState } from "react";

function useTypewriter(text = "", speed = 30, pending = false) {
  const [displayedText, setDisplayedText] = useState("");
  const [skipped, setSkipped] = useState(false);
  const latestText = useRef(text);

  latestText.current = text;

  useEffect(() => {
    if (skipped) {
      setDisplayedText(text);
      return;
    }

    setDisplayedText((current) => {
      if (text.startsWith(current)) {
        return current;
      }

      if (current.startsWith(text)) {
        return text;
      }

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
          if (current.startsWith(target)) {
            return target;
          }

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

        const remaining = target.length - base.length;
        const step =
          pending && remaining > 20
            ? Math.min(3, Math.ceil(remaining / 5))
            : 1;

        return target.slice(
          0,
          Math.min(target.length, base.length + step)
        );
      });
    }, speed);

    return () => clearInterval(timer);
  }, [speed, pending, skipped]);

  function skip() {
    setSkipped(true);
    setDisplayedText(latestText.current);
  }

  const isTyping = !skipped && displayedText !== text;

  return { displayedText, isTyping, skip };
}

export default useTypewriter;
