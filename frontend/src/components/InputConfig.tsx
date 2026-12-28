import { useState } from 'react';
import LoadingIndicator from './LoadingIndicator';

type Field<T> = {
  value: T | null;
  oldValue: T | null;
  setValue: (value: T | null) => void;
};

type InputTextProps = {
  id?: string;
  describedBy?: string;
  name: string;
  updateCallback: (name: string, value: string | boolean | number | null) => void;
} & (({ type: 'text' } & Field<string>) | ({ type: 'number' } & Field<number>));

const InputConfig = ({
  id,
  describedBy,
  type,
  name,
  value,
  setValue,
  oldValue,
  updateCallback,
}: InputTextProps) => {
  const [loading, setLoading] = useState(false);
  const [success, setSuccess] = useState(false);
  const [failed, setFailed] = useState(false);

  const edit = (input: string | null) => {
    setFailed(false);
    setSuccess(false);
    if (type === 'number') {
      setValue(input ? Number(input) : null);
    } else {
      setValue(input);
    }
  };

  const handleUpdate = async (name: string, value: string | boolean | number | null) => {
    setLoading(true);
    setSuccess(false);
    setFailed(false);
    try {
      await updateCallback(name, value);
      setSuccess(true);
      setTimeout(() => setSuccess(false), 3000);
    } catch {
      setFailed(true);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div>
      <input
        id={id}
        disabled={loading}
        aria-describedby={describedBy}
        type={type}
        name={name}
        value={value ?? ''}
        onChange={event => edit(event.target.value)}
      />
      <div className="button-box">
        {value !== null && value !== oldValue && (
          <>
            <button disabled={loading} onClick={() => handleUpdate(name, value)}>
              Update
            </button>
            <button disabled={loading} onClick={() => edit(oldValue?.toString() ?? null)}>
              Cancel
            </button>
          </>
        )}
        {oldValue !== null && (
          <button disabled={loading} onClick={() => handleUpdate(name, null)}>
            Reset
          </button>
        )}
        {loading && <LoadingIndicator />}
        {success && <span role="status">Saved</span>}
        {failed && <span role="alert">Could not save. Check the value and try again.</span>}
      </div>
    </div>
  );
};

export default InputConfig;
