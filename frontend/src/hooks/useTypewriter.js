
import { useEffect, useState } from "react";

function useTypewriter(text = "", speed = 30) {
  const [displayedText, setDisplayedText] = useState("");
  const [skipped, setSkipped] = useState(false);

  useEffect(() => {
    if (skipped) {
      setDisplayedText(text);
      return;
    }

    if (!text) {
      setDisplayedText("");
      return;
    }

    const timer = setInterval(() => {
      setDisplayedText((current) => {
        if (current.length >= text.length) {
          clearInterval(timer);
          return current;
        }

        return text.slice(0, current.length + 1);
      });
    }, speed);

    return () => clearInterval(timer);
  }, [text, speed, skipped]);

  function skip() {
    setSkipped(true);
    setDisplayedText(text);
  }

  const isTyping = !skipped && displayedText.length < text.length;

  return { displayedText, isTyping, skip };
}

export default useTypewriter;
