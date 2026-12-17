// Display hints only. The server's original error is available under Details.
export function queueIssue(message: string) {
  if (/private video|video is private/i.test(message))
    return ['Private', 'Check that the signed-in account has access before retrying.'];
  if (/members[- ]only|channel.s members|join this channel|membership required/i.test(message))
    return ['Members only', 'Check channel membership and sign-in before retrying.'];
  if (/premium only|premium account|requires youtube premium/i.test(message))
    return ['Premium required', 'Check access with the account used for downloads.'];
  if (
    /sign in|log in|login required|authentication required|cookies? (?:are )?(?:expired|invalid)/i.test(
      message,
    )
  )
    return ['Sign-in required', 'Check authentication in Application settings.'];
  if (
    /video unavailable|has been removed|no longer available|not available in your country/i.test(
      message,
    )
  )
    return ['Unavailable', 'Check whether the source is still available.'];
  if (/timed? out|timeout|connection reset|too many requests|http error (429|5\d\d)/i.test(message))
    return ['Temporary error', 'Wait before retrying this download.'];
  return ['Download failed', 'Review the details before retrying.'];
}
