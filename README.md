# MAL-Stremio Addon

This Stremio addon allows users to access their anime lists from MyAnimeList (MAL) directly within the Stremio media
center. With this addon, you can easily keep track of your watched anime, plan to watch, and more, all from the
convenience of Stremio.

---

## Usage 🧑‍💻

- **User's Anime Lists**: View your personal anime list from MyAnimeList, including the titles you have watched, plan to
  watch, and any other categories you have set up.
- **Genre Filtering**: Filter the content based on genres, such as Action, Adventure, Comedy, Drama, etc.
- **Content Tracking and Syncing from within Stremio**:
    - Syncing is based on playback. Stremio tells the addon when you start and stop watching, and how far through the
      video you got.
    - An episode or movie only counts as watched once you've watched **at least 80%** of it.
    - When you **start** watching something in your "plan to watch" list, it's moved to "watching". Your episode count
      isn't changed until you finish the episode.
    - When you **finish** an episode (80% or more):
        - Shows in your "plan to watch", "watching" or "on hold" lists are moved to "watching" and the episode count is
          updated. A show is moved to "completed" when you finish its last episode.
        - Movies are moved to "completed".
        - Re-watching an episode you've already watched doesn't change anything.
    - Anime in your "dropped" list is never changed automatically, and starting an "on hold" show doesn't resume it.
      Only finishing a new episode does.
    - Anime that isn't on your list is only added if "track unlisted anime" is enabled in the addon settings.

**Updating from an older version**: older installs synced by having Stremio request subtitles, which marked episodes as
watched as soon as playback started. That still works for now, but to get playback-based syncing you need to reinstall
the addon: sign in on [the addon website](https://mal-stremio.vercel.app/) and install it again in Stremio.

## Installation 🛠️

To install the addon:

1. Visit [The Addon Website](https://mal-stremio.vercel.app/) and generate an API Key for MyAnimeList using the "
   Generate Token" button. This will redirect you to the MyAnimeList authentication page.
2. Log in to your MyAnimeList account and authorize the addon to access your anime list.
3. After authorization, a manifest URL will be generated. Copy the manifest URL.
4. Open Stremio and go to the addon search box.
5. Paste the copied manifest URL into the addon search box and press Enter. Alternatively, you can click "Open In
   Stremio" to automatically add the addon to Stremio.
6. In Stremio, click install, and the addon will be added and ready for use.

**NB**: If no content is being displayed, it could be the result of your session expiring. To renew your session, return
to the [Addon's website](https://mal-stremio.vercel.app/) to "Sign in with MyAnimeList" or "Refresh MyAnimeList
Session". Afterwards, content should then show up in Stremio.

---

## Support

If you encounter any issues or have any questions regarding the addon, feel free
to [report them here](https://github.com/SageTendo/mal-stremio-addon/issues).

If you like this addon, consider supporting me with a coffee :)
<div style="text-align: center;">
<p>
<a href="https://ko-fi.com/F1F41JO2XK" target="_blank">
<img height="36" style="border:0; height:36px;" src="https://storage.ko-fi.com/cdn/kofi2.png?v=6" alt="Buy Me a Coffee at ko-fi.com" />
</a>
</p> 
or
<p>
<img 
src="https://storage.ko-fi.com/cdn/useruploads/F1F41JO2XK/qrcode.png?v=74585730-fc82-4b60-b45b-0faf704f5f07?v=2"
style="width: 200px; height: 200px;"
 alt="Kofi QR"/>
</p>
</div>

---

## API References

This addon is developed using the following APIs:

- **Stremio Addon SDK**: This SDK provides the necessary tools and functions to create addons for Stremio. You can refer
  to the [official Stremio Addon SDK documentation](https://github.com/Stremio/stremio-addon-sdk) for more information.

- **MyAnimeList (MAL)**: MyAnimeList is a popular online community and database for anime and manga enthusiasts. This
  addon utilizes the MyAnimeList API to fetch and display user-specific anime list data. You can explore
  the [MyAnimeList API Documentation](https://myanimelist.net/apiconfig/references/api/v2) for more details.

- **Stremio-Kitsu-Anime**: Unofficial Kitsu anime catalog for Stremio. Credits
  to [TheBeastLT](https://github.com/TheBeastLT/stremio-kitsu-anime).

Please refer to these API references for detailed information on how to interact with the respective APIs.

---

## Acknowledgements

- **Animeo**: Inspiration for the content syncing functionality. [More info here](https://github.com/Jenrykster/animeo).