Apply campaign-specific copy rules to all post_*.txt files in data/out/bundles/.

The user will provide the campaign guidelines in $ARGUMENTS or in their message.

Parse the following from the guidelines:
1. The required attribution / call-to-action sentence (e.g. "Watch … full episode on …")
2. Required hashtags (e.g. #TheDharMannPodcast #PaidPartner)
3. Platform-specific @handles:
   - TikTok handle
   - Instagram Reels handle
   - YouTube Shorts handle
   - Facebook handle (often none)

If any of these are ambiguous, ask the user to clarify before proceeding.

Then write and execute a Python script that:
1. Finds all post_*.txt files under data/out/bundles/ recursively
2. Determines the platform from the filename (post_tiktok.txt → tiktok, etc.)
3. Skips files that already contain the attribution sentence (idempotent)
4. Rewrites each file with this structure:

   {title}

   {description}

   {attribution sentence}

   {platform @handle}    ← omit this paragraph if the platform has no handle

   {required_hashtags} {existing_hashtags}

   Required hashtags are prepended; existing hashtags are kept and deduplicated.

5. Print a summary: N updated, N skipped.

After the script runs, show the contents of one updated file so the user can confirm it looks correct.
