# table of contents

0. [website usage guide](#website-usage-guide)
1. [foreword](#foreword)
2. [what even is a PRNG?](#what-even-is-a-prng)
3. [how minecraft does it](#how-minecraft-does-it)
4. [CU's approach](#cus-approach)
5. [initial brainstorming](#initial-brainstorming)
6. [the harsh reality: a tragedy in two acts](#the-harsh-reality-a-tragedy-in-two-acts-act-1)
    - [act 1. the noise problem](#the-harsh-reality-a-tragedy-in-two-acts-act-1)
    - [why this kills every other reversing attempt](#why-this-makes-every-other-oregen-and-border-generation-reversing-not-possible)
    - [act 2. the IEnumerator problem](#the-harsh-reality-a-tragedy-in-two-acts-act-2)
7. [adaptation](#adaptation)
    - [getting the game logic out](#getting-the-game-logic-out)
    - [what is a prefab?](#what-is-a-prefab)
    - [running a world](#running-a-world)

# website usage guide

Layer: the layer to generate. Layer 1 is Gravel lands, 2 is Deeper gravel lands, 3 puts you in Dried Desert. 10 puts you in Where We Must Reach.

Force Merc: The game has chip sites (usually 1 per layer, but some layers do not have them), where you must collect all of these chips in a Mercenary ending run. If you are doing a Mercenary run (i.e. by picking up a Nano-tech scanner in layer 1), the game garauntees the spawn of the chip on all applicable layers. otherwise, the game still spawns these structures 25% of the time.

Force Modifier: The game randomly rolls for a modifier on the end of world generation. Most of these are gameplay modifiers, and do not affect worldgen at all. However, Flooded, Dry, Infested, Ionized, and Rich all add things to worldgen.

Use Season: On layer 0, depending on the machine's calander time, the game may spawn in extra festives in the life pod you spawn in (i.e. where the blue Jimmy plush is placed, symbolizing player spawn). Halloween spawns hard candy and a jackolantern, while Holiday spawns in a lush festive tree, and a present! how nice...

Seed: The initial seed the game generates with. The same seed will result in the same world.

On the right, there is Worldgen settings, as a json. The run settings preset below is of the "Tough" preset. If you own the game and have a preset you want to insert, put it into the preset field. Otherwise, the JSON field is equally editable, and valid updates to the JSON field will generate a preset code that can be inserted into the game itself.

The console is different from the developer console. It acts as the execution's output, kind of. If it errors, though, it is still recommended to send both the site console and the developer console to `furry@sillyy.gay`'

Detailed operation guides are available below the canvas on https://spectra.sillyy.gay

# writeup

## foreword

this project started off as a seedcracking tool for Casualties: Unknown (CU).

i had some experience doing minecraft seedcracking back in the day. CU uses procedural generation, and so i thought it'd be simple enough to apply the same ideas.

well. not really.

## what even is a PRNG?

there is no such thing as truly random number generation. computers are deterministic machines. they follow instructions, and instructions always produce the same output given the same input. so when a program needs a "random" number, it has to fake it.

this is where **pseudorandom number generators** (PRNGs) come in. "pseudo" meaning fake-but-good-enough. the numbers these algorithms produce _look_ random, and pass most statistical tests for randomness, making them good enough for most applications. (including games!)

since PRNGs are algorithms, they're deterministic. an algorithm that doubles a number will always return 12 if you give it 6. a PRNG given the same starting conditions will always produce the exact same sequence of "random" numbers.

those starting condition(s) are called a **seed**, or the initial value the PRNG uses to kick things off. if you've played minecraft before, you've probably seen the seed field when creating a world. type "toiletpaper", and your friend types "toiletpaper" on their machine across the world, and you'll both end up with the exact same world. because the seed is the same, the PRNG runs identically, and the output is identical.

think a piece of math homework. the same problems (9 x 2, 5 + 7, the integral of the gaussian function) will always yield the same outputs (18, 13, root pi). well, that's if you do it correctly. and computers always do it correctly.

## how minecraft does it

minecraft's world generation runs on a PRNG, specifically Java's implementation of a **Linear Congruential Generator** (LCG). each "step" of the algorithm looks like this:

```
next_seed = (current_seed * 0x5DEECE66DL + 0xBL) & ((1L << 48) - 1)
```

multiplication, addition, and a bitmask. very deterministic.

the implication is powerful: if you can _observe_ something about a generated world (a specific structure, a biome layout, a certain cave), a program that understands minecraft's generation algorithm could, in theory (and in practice!), **reverse-engineer the seed** that produced it. that's seedcracking.

but this project isn't about minecraft.

## CU's approach

CU is built on Unity, which means it uses **UnityEngine.Random** as its PRNG, specifically an algorithm called **xorshift128**.

xorshift128 differs from minecraft's LCG in one key way: instead of a single seed value, it maintains a **state** made up of **four 32-bit numbers**. 4 numbers x 32 bits each = 128 bits total. xorshift*128*.

each "step" of the algorithm takes that 4-number state and produces a new one, like this:

```python
def xorshift_next(state):
    s0, s1, s2, s3 = state
    t = s0
    t = (t ^ (t << 11)) & 0xFFFFFFFF  # XOR with a left-shifted version of itself
    t = (t ^ (t >> 8))  & 0xFFFFFFFF  # XOR again with a right-shifted version
    t = (t ^ s3 ^ (s3 >> 19)) & 0xFFFFFFFF  # mix in s3
    return (s1, s2, s3, t)  # shift the state along, appending the new value
```

the `& 0xFFFFFFFF` parts are just keeping each number clamped to 32 bits to prevent the numbers from growing unboundedly and breaking the math. the "xor" and "shift" operations (the `^` and `<<`/`>>`) are what give the algorithm its name, and they're chosen specifically because they produce output that's statistically well-distributed. "fake but good enough".

the state effectively acts like a sliding window: each step, the oldest value (`s0`) gets consumed and transformed into a new value (`t`), which gets appended at the end. so the state is always four numbers, always moving forward.

## initial brainstorming

since both minecraft and CU use a deterministic (reversible) PRNG, i initially thought reversing a seed would be pretty trivial. a CU world is 1024x1024, which should be plenty of evidence to reverse engineer a world. minecraft's java PRNG has a total of 2^48 total states, and its reversible! CU's xorshift128 only...

...well. since theres 128 bits of state, theres a total of 2^128 - 1 states...

> minus one, because a state of all zeros would make no sense. the sequence of numbers with a zero'd state would just be [0, 0, 0, 0, 0, 0]... and that's not very random, is it?

```
2^48:                                    281,474,976,710,656
2^128-1: 340,282,366,920,938,463,463,374,607,431,768,211,455
10^24:                     1,000,000,000,000,000,000,000,000
```

these numbers are so large, the human mind cannot begin to comprehend it's size. 10^24 is the upper limit of the amount of stars in the observable universe, and the amount of states in xorshift128 far outsizes such...

minecraft seedcracking was brute-forcable, since worldgen uses some magic that makes it only use "derived seeds", and with some filtering the number can be bought down to 2^20. which is 1,048,576. a process known as lattice filtering.

in other words, minecraft worldgen makes use of "constraints". imagine a game of guess who:

```
start of game: 2^48 suspects.
it has a shipwreck at (557, 1158): 2^30 suspects left
village containing a blacksmith at (312, 693): 2^20 seeds left
```

at this point, is is completely possible to just brute force them, but throw in one more ruined portal and you'll be left with 1-5 seeds. this is all possible due to GPU parallelism and a lot of smart thingymagics that i'll skip over.

...well then. its fine! no problem! CU has structures! building entities! loads of stuff! corpses, glowfruits, hell the world border (infinirock) makes use of a random that you can reverse!!!!

...right?

## the harsh reality: a tragedy in two acts, act 1

ok so. `WorldGenerateTerrain()`. this is the function. this is where the dirt happens. let's look inside.

```c#
FastNoiseLite caveNoise = new FastNoiseLite(Random.Range(0, int.MaxValue));
caveNoise.SetNoiseType(FastNoiseLite.NoiseType.Cellular);
caveNoise.SetFrequency(0.06f);
...
FastNoiseLite dirtPerlinNoise = new FastNoiseLite(Random.Range(0, int.MaxValue));
...
FastNoiseLite frequencyMap = new FastNoiseLite(Random.Range(0, int.MaxValue));
...
FastNoiseLite biomeMap = new FastNoiseLite(Random.Range(0, int.MaxValue));
```

four `Random.Range(0, int.MaxValue)` calls, back to back, each one seeding an entirely separate FastNoiseLite instance. and that's just for depth 0-1. scroll down and every single biome depth reinvents this wheel with its own cocktail of 2, 3, sometimes 5 noise layers (`biomeMap`, `biomeMap2`, `marbleMap`, `toxicNoise`, `caveNoise`... the variable naming alone should tell you this man was not optimizing for my sanity).

here's the thing minecraft has that CU doesn't: a single seed feeding into one well-understood, published, reverse-engineered-to-death noise algorithm. CU instead takes the xorshift128 stream and chops it up into a dozen little sub-seeds, each one feeding a _different_ noise function (`Cellular`, `Perlin`, `Value`, `OpenSimplex2`, `OpenSimplex2S`...), each with its own frequency, octaves, lacunarity, gain, weighted strength, domain warp type, domain warp amplitude. look at this guy:

```c#
biomeMap.SetFractalType(FastNoiseLite.FractalType.FBm);
biomeMap.SetFractalOctaves((this.biomeDepth == 2) ? 2 : 3);
biomeMap.SetFractalGain(0.49f);
biomeMap.SetFractalWeightedStrength(2.34f);
biomeMap.SetDomainWarpType(FastNoiseLite.DomainWarpType.OpenSimplex2);
biomeMap.SetDomainWarpAmp(22f);
```

even if (and this is a MASSIVE if) you could somehow stare at the generated terrain and extract "the cellular noise at frequency 0.045 with euclidean-squared distance and 1.0 jitter must have had seed X at this coordinate", minecraft's LCG reversal works because the LCG step is a simple linear operation on a single 48-bit state. you can write the inverse function on paper. there is no "inverse Perlin noise" in the same sense. these noise algorithms invertible, going from "here's a noise field sampled at 1024x1024 points" back to "here's the one 32-bit integer that seeded it" is straight up impossible. it's a "please invert an opaque hash-adjacent function with no published inverse" problem.

"okay but you can use z3" good luck throwing that at z3. z3 wants constraints it can reason about algebraically. "this pixel is non-air because cellular_noise(x,y) > -0.715" is not a constraint. damn.

and it gets worse, because the noise layers then gets **combined**:

```c#
if (this.worldBlocks[i, num3] > 0 && noise < -0.1f)
{
    this.worldBlocks[i, num3] = (((double)noise < -0.33) ? 16 : 2);
}
if (this.worldBlocks[i, num3] > 0 && Random.Range(0f, 1f) > 0.99f)
{
    this.worldBlocks[i, num3] = (ushort)Random.Range(1, 5);
}
if (biomeMap.GetNoise((float)i, (float)num3) > 0.1f)
{
    this.worldBlocks[i, num3] = (ushort)Random.Range(3, 5);
}
```

`caveNoise` decides if a block exists at all. `dirtPerlinNoise` can override it to dirt or soil. **a fresh, uncorrelated `Random.Range` call** can override _that_ to scrap/trash piles, 1% of the time, independently, per-tile. `biomeMap` can override _that too_. every single block in the final world is the output of a cascade of overlapping, independently-seeded, nonlinearly-combined systems, where the last writer wins and you, the observer, only get to see the final material of the tile. so much information is lost in the final result, it might as well be a shredder.

so no. no "guess who". no "shipwreck at (557, 1158), 2^30 suspects left". you can't even write down a single clean constraint, because you don't know _which_ generator produced any particular tile, let alone invert the generator that did.

## why this makes every other oregen and border generation reversing not possible

well, since the initial terrain block placing is the literal skeleton of the world, oregen will rely on it. placing structure relies on the initial terrain block positions as it relies on raycasting downwards to be placed on ground (which as a reminder is placed by the initial terrain block placing pass). therefore, seedcracking is effectively impossible past the initial pass. dang.

## the harsh reality: a tragedy in two acts, act 2

ok but let's be generous. let's pretend act 1 didn't happen. let's pretend FastNoiseLite was secretly linear and z3-friendly and none of the overwrites mattered. there's a second, much larger problem:

```c#
private IEnumerator GenerateWorld()
{
    this.loadingObject.SetActive(true);
    this.generatingWorld = true;
    yield return this.WorldPreprocess();
    yield return this.WorldCreateBackground();
    yield return this.WorldGenerateTerrain();
    ...
}
```

`WorldGenerateTerrain()` is also an `IEnumerator`. and inside it:

```c#
int num2 = tileCounter;
tileCounter = num2 + 1;
if (tileCounter > 100)
{
    tileCounter = 0;
    yield return null;
}
```

every 100 columns of world generated, it does `yield return null`. _control gets handed back to unity for a full frame_, and then resumes next frame. worldgen is spread across dozens, sometimes hundreds of frames (1024 columns, yielding every 100 iterations of the outer loop, across up to 5+ noise samples and however many ore/liquid/structure passes happen afterward).

when the control is handed back into the thread, other threads continue. everything else in the scene keeps going, and we cannot accurately predict which is running. well, unless we simulate the _entire damn game_...

UnityEngine.Random is a **global, shared PRNG state.** there's one xorshift128 state for the whole engine, not one per-system. so every single `Random.value` call anywhere consumes a "turn" from the same stream that world generation is trying to read from.

which means the number of PRNG steps between any two "meaningful" world-gen random calls is **not a fixed, computable quantity.** it depends on:

- what other scripts happen to be active and rolling their own randoms during those frames
- unity's undefined/configurable script execution order
- how many entities got instantiated mid-gen and immediately called `Random` in their own `Awake()`

even if you had a flawless oracle that could invert every noise function perfectly (we don't, see act 1), you'd still need to know the **exact sequence** of `Random` calls from the start of the session to reconstruct anything, because xorshift128's state only tells you the _next_ numbers, not "the next number assuming you skip forward exactly N nonsense calls from some unrelated earthquake timer." and that N is... not... derivable, unless you hook into the game's internals. much less from a screenshot of a finished world.

so between act 1 (the noise itself isn't invertible, and the layers are overwritten and unobservable individually) and act 2 (the PRNG stream is shared, global, and polluted by an unknowable number of calls from unrelated systems running on unrelated frames), seedcracking minecraft is a lattice reduction problem with GPU optimizations. seedcracking CU is, well... theres just not enough information.

that's the tragedy.

---

## adaptation

but at that point, i'm already so deep inside worldgen, might as well make the most of it.

i couldn't work backwards from a finished world to its seed. but i _could_ take the game's generation code, run it forward outside the game, and see what a seed makes. that turned the project from a seedcracker into a terrain viewer.

## getting the game logic out

the first problem was that CU's worldgen is written in C# and expects to run inside Unity. reimplementing all those functions by hand in Python would mean translating a lot of code, and every small mistake could change the random-call order or the resulting map.

so i wrote a small (small??) C#-to-Python transpiler. it parses the decompiled C# scripts, finds the world-generation methods i need, and translates the supported bits into Python. it's far from a general-purpose C# compiler, since Python and C# have completely different design philosophies. though for a single class in a game, it'll suffice. after transpilation, all that's left is a few Unity-specific expressions that require patching. the resulting code still calls things like `Random.Range`, `Vector2`, `Mathf`, and `Resources.Load`, so the Python side provides shims for those Unity APIs.

that lets the generator keep most of its original shape. instead of translating the meaning of every line myself, i can run the translated methods against a Python model of the world. my modified transpiler also allowed some cheeky speedups with WebGPU, saving around two seconds in terrain generation using the GPU to calculate the fastnoiselite.

im quickly glazing over the complexity of turning Unity C# into Python here. there are tons and tons of differences, and the transpiler itself took me 4 iterations (pre-spectra1, spectra1, spectra2, spectra3). in total, it took about 30 hours. and then, you have the shimming part, which easily took 60-70 hours.

needless to say, Unity C# to python is really, really not easy.

## what is a prefab?

we're done with simple block placing. the skeleton of the world is there, now we need to load structures, entities. these things are stored as Unity prefabs. "reusable objects that can contain tilemaps, entities, transforms, and other metadata", basically. the Python version can't just call Unity's `Resources.Load`, because Unity isn't running in the browser.

so thats another thing i'll have to shim.

the packager reads the game's serialized prefab files and extracts the bits worldgen needs. it maps block IDs (because Unity just cant stop NOT USING GUIDs), records each tilemap, and captures entity details (position, scale, rotation, and whether it needs ground beneath it). those extracted templates are written into `structures.pkg`; the translated generation functions (at least, the ones i dont manually rewrite and put into `Environment`) gets built and compiled into `terrgen.py`. the packager also embeds the ice-biome map (layer 6) and copies the generated files into the spectra3's static folder.

Unity uses `Resources.Load` to look up one of those packaged templates. in python it does the same thing. you will have no idea how long this step took, and i would like you to never try. please, save your sanity.

## running a world

the browser app runs Python through Pyodide. give it a seed, choose a layer, and it turns the seed into the generator's starting random state, prepares the run settings, and executes the translated generation code. The resulting block grid and entity records are then drawn in the terrain viewer. you can also change settings such as loot and trap density, force a modifier, choose a season, or ask for a mercenary run.

SPECIFICALLY:
the terrain pass builds the actual tile layout from CU's noise maps 1:1. caves, solid ground, and the likes are generated from the same functions the game uses. structure placement then stamps prefab tilemaps into that terrain, similar to what the actual game does.

entities have placement rules too. for a plant, crate, corpse, or trap, the generator chooses positions, checks the surrounding blocks, and often casts toward the ground to find a valid place to attach it. some objects can be flipped or rotated; others need a particular kind of ground, an empty space, or a solid floor. a corpse, for example, is only eligible where there is solid ground under it. a ceiling plant is placed by checking in the opposite direction from a floor plant.

the lists of things to place change with the biome. shallower areas get their own plants, crystals, and loot; deeper areas bring in different hazards and vegetation. layer 6 can place ice stalagmites and snowstriders, layer 7 has its own mushrooms and ceiling growths, layer 8 is filled with crystals (whos effects ive painstakingly calculated and stored in their nbt data, just to be a _little more accurate_). trap and loot settings scale those placement chances. ore generation has depth rules as well, copper is ubiquitous (unless you change the run settings) across all layers, while titanium can only spawn on layer 5 and above. unless you roll (or force) the Rich modifier, of course.

that doesn't mean the browser is a perfect Unity emulator. physics, prefab components, and rendering are represented only as far as world generation needs them, and the result is best-effort.

but i got closure, my autism is fed. and i get to go and rest after 130 hours of solo coding, and more than 120 hours of dnspying and revving.
