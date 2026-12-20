import os
from typing import List, Optional, Dict
import requests
from datetime import datetime, timedelta
import logging
from app.core.config import settings

logger = logging.getLogger(__name__)


class TwitterService:
    def __init__(self):
        key = settings.BLIPBIRD_API_KEY.strip()
        self.use_blipbird = bool(key)
        self.api_key = key or settings.TWITTER_API_KEY.strip()
        host = "api.blipbird.com" if self.use_blipbird else "api.twitterapi.io"
        self.base_url = f"https://{host}/twitter/tweet/advanced_search"
        logger.info(f"Initialized TwitterService with base URL: {self.base_url}")
        logger.debug(f"API Key loaded: {'Yes' if self.api_key else 'No'}")

    def parse_twitter_date(self, date_str: str) -> datetime:
        """Parse Twitter's date format to datetime object"""
        try:
            # Twitter date format: "Thu Apr 10 16:49:33 +0000 2025"
            return datetime.strptime(date_str, "%a %b %d %H:%M:%S %z %Y")
        except Exception as e:
            logger.warning(f"Error parsing date {date_str}: {e}")
            return datetime.min

    def get_user_tweets(
        self,
        usernames: List[str],
        limit: int = 10,
        hours: Optional[int] = None,
        filters: Optional[Dict[str, List[str]]] = None,
    ) -> List[dict]:
        """
        Get tweets from multiple users with optional time filtering and content filtering
        Args:
            usernames: List of Twitter usernames to fetch tweets from
            limit: Maximum number of tweets to return
            hours: Optional time filter in hours
            filters: Optional dictionary mapping usernames to lists of keywords to filter by
        """
        try:
            logger.info(
                f"Fetching tweets for usernames: {usernames}, limit: {limit}, hours: {hours}, filters: {filters}"
            )
            headers = {"X-API-Key": self.api_key}
            all_tweets = []

            for username in usernames:
                # Build query parameters - match curl command format exactly
                query = f"from:{username}"

                # Add time filter if specified
                if hours:
                    start_time = datetime.utcnow() - timedelta(hours=hours)
                    query += f" since:{start_time.strftime('%Y-%m-%d_%H:%M:%S_UTC')}"

                params = {"query": query}
                if self.use_blipbird:
                    params["queryType"] = "Latest"

                logger.info(f"Making request to Twitter API for username: {username}")
                logger.debug(f"Request URL: {self.base_url}")
                logger.debug(f"Request params: {params}")

                # Make API request
                response = requests.get(
                    self.base_url,
                    headers=headers,
                    params=params,
                    timeout=30,
                    allow_redirects=False,
                )

                logger.info(f"Twitter API response status: {response.status_code}")

                if response.status_code != 200:
                    response.raise_for_status()
                    raise RuntimeError(f"Unexpected search status {response.status_code}")

                # Add tweets to collection
                response_data = response.json()

                if (
                    not isinstance(response_data, dict)
                    or response_data.get("status") == "error"
                    or not isinstance(response_data.get("tweets"), list)
                ):
                    raise RuntimeError(f"Invalid Twitter search response for {username}")

                tweets = response_data["tweets"]
                logger.info(f"Retrieved {len(tweets)} tweets for username: {username}")

                # Transform tweets to match expected format
                transformed_tweets = []
                for tweet in tweets:
                    # A search hit without an author cannot populate a feed card.
                    if not isinstance(tweet, dict) or not tweet.get("author"):
                        continue
                    # Apply filters if they exist for this username
                    if filters and username in filters:
                        keywords = filters[username]
                        tweet_text = tweet["text"].lower()
                        if not any(
                            keyword.lower() in tweet_text for keyword in keywords
                        ):
                            continue

                    transformed_tweet = {
                        "id": tweet["id"],
                        "text": tweet["text"],
                        "created_at": tweet["createdAt"],
                        "author": {
                            "username": tweet["author"]["userName"],
                            "name": tweet["author"]["name"],
                            "profile_image_url": tweet["author"]["profilePicture"],
                        },
                        "public_metrics": {
                            "retweet_count": tweet["retweetCount"],
                            "reply_count": tweet["replyCount"],
                            "like_count": tweet["likeCount"],
                            "quote_count": tweet["quoteCount"],
                        },
                    }
                    transformed_tweets.append(transformed_tweet)

                all_tweets.extend(transformed_tweets)

            # Sort all tweets by date
            all_tweets.sort(
                key=lambda x: self.parse_twitter_date(x["created_at"]),
                reverse=True,  # Most recent first
            )

            # Limit after sorting all tweets
            limited_tweets = all_tweets[:limit]
            logger.info(
                f"Returning {len(limited_tweets)} tweets after sorting and limiting"
            )
            return limited_tweets

        except Exception as e:
            logger.error(f"Error in get_user_tweets: {str(e)}", exc_info=True)
            raise
