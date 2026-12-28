import getApiUrl from '../configuration/getApiUrl';
import defaultChannelIcon from '/img/default-channel-icon.jpg';

type ChannelIconProps = {
  channelId: string;
  channelThumbUrl: string | undefined;
};

const ChannelIcon = ({ channelId, channelThumbUrl }: ChannelIconProps) => {
  let src = `${getApiUrl()}${channelThumbUrl}`;

  if (!channelThumbUrl) {
    src = defaultChannelIcon;
  }

  return (
    <img
      loading="lazy"
      width={80}
      height={80}
      src={src}
      alt={`${channelId}-thumb`}
      onError={({ currentTarget }) => {
        currentTarget.onerror = null; // prevents looping
        currentTarget.src = defaultChannelIcon;
      }}
    />
  );
};

export default ChannelIcon;
