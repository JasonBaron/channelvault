import getApiUrl from '../configuration/getApiUrl';
import defaultChannelImage from '/img/default-channel-banner.jpg';

type ChannelIconProps = {
  channelId: string;
  channelBannerUrl: string | undefined;
};

const ChannelBanner = ({ channelId, channelBannerUrl }: ChannelIconProps) => {
  let src = `${getApiUrl()}${channelBannerUrl}`;

  if (!channelBannerUrl) {
    src = defaultChannelImage;
  }

  return (
    <img
      loading="lazy"
      width={1200}
      height={200}
      src={src}
      alt={`${channelId}-banner`}
      onError={({ currentTarget }) => {
        currentTarget.onerror = null; // prevents looping
        currentTarget.src = defaultChannelImage;
      }}
    />
  );
};

export default ChannelBanner;
