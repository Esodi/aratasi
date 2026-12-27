# aratasi changes

## 1.0.0 (2026-12-27)

The first version. Built on Blender 5.2.6 LTS, and it opens and saves the same `.blend` files.

### In it

- Six stages (Model, Sculpt, Paint, Animate, Light, Render), one column of settings for the stage, and every
  control one click away.
- A guided first project, three render quality choices with time estimates, and health checks.
- An assistant, off until you turn it on with the **Assistant** button: Claude online with your own API key, or a
  model running on your computer through Ollama. It asks before running a script and keeps a copy of your file
  before changing it.
- Its own name, icons, splash picture, colours and typeface.

### Known limits

- AMD ray tracing acceleration and Intel graphics cards are not switched on.
- The assistant has not yet been tried against Claude itself.
- A slow view in heavy scenes, very high detail sculpting and large simulations are as they were.
