title: Sound, speech and music
for: people who talk, narrators, sound effects, background music
stage: ANIMATE
words: sound, audio, noise, voice, voiceover, voice-over, speech, speak, talk, says, saying, dialog, dialogue, conversation, narrat, tts, text to speech, music, soundtrack, song, melody, tune, score, footstep, loud, quiet, hear, listen, sing, whisper, shout
here: say, tell, step, crash, rain, thunder, volume
tools: speak, add_music, add_sound
---
Three tools: speak for everything that is said, add_sound for what is heard, add_music for the music. They balance themselves: speech in
front, then effects, music, surroundings. Change volume only when asked.

timeline lists what happens at which frame: movements, landings, steps, cuts, words, beats. Read it before you set one thing to another, and
once at the end to see that they meet. The order matters, because each step needs the frames of the one before:
1. What is said, with speak: one call for each sentence or turn. The answer gives the frame of every word. In a film that lives from its
   words this comes first, and the movements are set to it.
2. What moves: act, travel, animate, simulate. A gesture belongs on the word it goes with: use that frame as first_frame.
3. The shots, with film: a cut goes to whoever speaks, a little before the first word.
4. Sounds of what moves: STEPS for each figure that walks, IMPACTS for what falls (names for several), ROLLING for a ball or barrel, ENGINE for what drives. They
   find their own frames, and follow if the movement is changed later. Never count frames for them.
5. Sounds at a moment: DOOR, SPLASH, EXPLOSION, BELL and others, or a file, with name of the thing it comes from. when (LANDS, STOPS,
   GOES_BY...) ties it to what that thing does; otherwise first_frame of when it is seen.
6. The place: one or two of RAIN, WIND, SEA, RIVER, FIRE, BIRDS, CRICKETS, TRAFFIC. A place outdoors is never quite silent.
7. Music last, when the film has its length: add_music with a mood that fits the scene, not each moment of it.

Speech:
- Write it as it is spoken: short sentences, numbers and signs as words if they are read wrongly. About 14 letters are one second.
- name is the figure; it keeps its voice, and its mouth moves with the words by itself. Show it: a CLOSE or HEAD shot from the front. A
  narrator is any other name. Two people never talk at once: leave out first_frame and each waits for the one before.
- The person's own voice: voice PERSON for a line they want to say themselves, file for a recording they have. You cannot record: they press
  the microphone on the line in the film strip. Work on with the stand-in, and tell them which lines wait for them.
- Only the languages installed in Windows can be spoken. If one is missing, say so to the person; do not write it in another.
- For a mood use speed and pitch a little: sad 85 and -1, excited 115 and 1; and small_motion EXPRESSION for the face.

Music:
- CALM and ROMANTIC under talk, EPIC for size, TENSE before something happens, SCARY has no tune, ACTION for a chase.
- Cut the shots on the beats it names. Another seed is another tune. A song of the person's own: file.

What is not seen or felt needs no sound. You cannot hear it, so read the measured line at the end of each answer: speech
stands at least 7 dB above the rest, the peak stays under -1 dB. Tell the person to listen, and which sounds are where.
