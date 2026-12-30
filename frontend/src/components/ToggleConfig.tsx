import { useId } from 'react';

type ToggleConfigProps = {
  name: string;
  id?: string;
  label?: string;
  value: boolean;
  text?: string;
  updateCallback: (name: string, value: boolean) => void;
  resetCallback?: (arg0: boolean) => void;
  onValue?: boolean | string;
  offValue?: boolean | string;
};

const ToggleConfig = ({
  name,
  id,
  label,
  value,
  text,
  updateCallback,
  resetCallback = undefined,
}: ToggleConfigProps) => {
  const generated = useId();
  const inputId = id ?? generated;
  return (
    <div className="toggle">
      {text && <p>{text}</p>}
      <div className="toggleBox">
        <input
          id={inputId}
          aria-label={label ?? text ?? name.replaceAll(/[._]/g, ' ')}
          name={name}
          type="checkbox"
          checked={value}
          onChange={event => {
            updateCallback(name, event.target.checked);
          }}
        />

        <label htmlFor={inputId} className={value ? 'onbtn' : 'ofbtn'}>
          {value ? 'On' : 'Off'}
        </label>
      </div>

      {resetCallback !== undefined && <button onClick={() => resetCallback(false)}>Reset</button>}
    </div>
  );
};

export default ToggleConfig;
