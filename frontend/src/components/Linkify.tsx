type LinkifyProps = {
  children: string;
  ignoreLineBreak?: boolean;
  onTimestampClick?: (seconds: number) => void;
};

// Treat descriptions, captions and comments as text, including any markup.
const Linkify = ({ children, ignoreLineBreak = false, onTimestampClick }: LinkifyProps) => {
  const parts = [];
  let offset = 0;
  for (const match of children.matchAll(/https?:\/\/[^\s<>"']+|\b(?:\d+:)?\d{1,2}:\d{1,2}\b|\n/g)) {
    const word = match[0];
    const start = match.index;
    parts.push(children.slice(offset, start));
    offset = start + word.length;
    if (word === '\n') {
      parts.push(ignoreLineBreak ? ' ' : <br key={start} />);
    } else if (word.startsWith('http')) {
      parts.push(
        <a key={start} href={word} rel="noopener noreferrer" target="_blank">
          {word}
        </a>,
      );
    } else if (onTimestampClick) {
      const seconds = word.split(':').reduce((total, part) => total * 60 + Number(part), 0);
      parts.push(
        <button
          key={start}
          type="button"
          className="timestamp-link"
          onClick={() => onTimestampClick(seconds)}
        >
          {word}
        </button>,
      );
    } else {
      parts.push(word);
    }
  }
  return (
    <span>
      {parts}
      {children.slice(offset)}
    </span>
  );
};

export default Linkify;
