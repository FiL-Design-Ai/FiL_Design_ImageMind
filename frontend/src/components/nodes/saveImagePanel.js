import { watch } from "vue";
import { fetchComfy, getJson, imageUrl } from "@/api/client";
import { ROUTE_PREFIX } from "@/constants/brand";
import { useI18n } from "@/composables/useI18n";
import { saveImageLabel } from "./saveImageLocale.js";
import { folderPickerMarkup, output, rootOptions, setupFolderPicker } from "./saveImageFolders.js";

const saveImageApi = ROUTE_PREFIX + "/save_image/";

export function mountSaveImagePanel(host, node, widget, resize) {
  const { state: locale } = useI18n();
  const l = text => saveImageLabel(text, locale.lang);
  const root = host.attachShadow({
    mode: 'open'
  })
  const subscriptions = []
  const observeSize = fn => {
    const obs = new ResizeObserver(fn);
    subscriptions.push(obs);
    return obs
  }
  const observeMutations = fn => {
    const obs = new MutationObserver(fn);
    subscriptions.push(obs);
    return obs
  }
  let ready = false
  root.innerHTML = `<style>
* {
  box-sizing: border-box
}

:host {
  display: block;
  color: #eee;
  font: 13px "Segoe UI", sans-serif;
  --lime: var(--fil-ui-accent);
  color-scheme: dark
}

main {
  width: min(460px, calc(100% - 32px));
  margin: 18px auto 32px
}

aside,
header,
.row,
.bar,
.split,
footer,
.ports,
.tags,
button,
.line {
  display: flex;
  align-items: center;
  gap: 7px
}

aside,
.split,
.ports,
header {
  justify-content: space-between
}

aside {
  font-size: 12px;
  color: #bbb;
  margin: 0 2px 9px
}

article {
  background: var(--fil-ui-panel);
  border-radius: 13px;
  box-shadow: 0 12px 30px #0006, 0 0 0 1px var(--fil-ui-hover)
}

header {
  padding: 0 11px;
  height: 37px;
  background: var(--fil-ui-panelAlt);
  border-radius: 13px 13px 0 0;
  font-size: 14px
}

svg {
  width: 16px;
  height: 16px;
  flex: none;
  stroke: currentColor;
  fill: none;
  stroke-width: 1.7;
  stroke-linejoin: round;
  stroke-linecap: round
}

header .line svg,
.path svg {
  color: var(--lime)
}

button,
input,
select {
  font: inherit;
  color: inherit;
  background: var(--fil-ui-panelAlt);
  border: 1px solid var(--fil-ui-line);
  border-radius: 6px;
  min-height: 30px;
  padding: 0 9px;
  min-width: 0
}

button,
select {
  cursor: pointer
}

button {
  justify-content: center;
  transition: background .18s, color .18s, border-color .18s;
  white-space: nowrap
}

button:hover,
select:hover {
  background: var(--fil-ui-hover);
  border-color: #555
}

button:active {
  transform: scale(.97)
}

:focus-visible {
  outline: 1px solid var(--lime);
  outline-offset: 1px
}

.flat {
  background: none;
  border: 0;
  min-height: 25px;
  padding: 2px 5px;
  color: #c8c8c8
}

.ports {
  padding: 6px 13px 8px;
  line-height: 20px;
  align-items: start
}

.ports span {
  display: block;
  position: relative
}

.ports span:before {
  content: '';
  position: absolute;
  background: #69b9ff;
  width: 9px;
  height: 9px;
  border-radius: 50%;
  left: -17.5px;
  top: 6px
}

.ports span+span:before {
  background: #aaa
}

.ports div+div {
  text-align: right
}

.ports div+div span:before {
  left: auto;
  right: -17.5px
}

section {
  padding: 0 13px 13px
}

.row {
  margin-bottom: 7px
}

.row>label {
  width: 72px;
  flex: none;
  color: #c8c8c8
}

.row input,
.row select,
.bar,
footer button {
  flex: 1
}

.bar {
  background: var(--fil-ui-panelAlt);
  padding: 3px;
  border-radius: 7px;
  gap: 2px
}

.bar button {
  flex: 1;
  border: 0;
  background: none;
  min-height: 25px;
  font-weight: 600;
  font-size: 12px;
  color: #bbb
}

.bar button:hover {
  background: var(--fil-ui-line)
}

.bar button.on,
.primary,
.primary:hover {
  background: var(--lime);
  color: #111;
  border-color: transparent;
  font-weight: 650
}

.tags {
  flex-wrap: wrap;
  gap: 5px;
  margin-left: 79px
}

.tags button {
  font-size: 11px;
  min-height: 23px;
  padding: 0 7px;
  color: #ccc;
  border-radius: 5px;
  gap: 4px
}

.tags button.active {
  background: var(--fil-ui-tint);
  color: var(--fil-ui-accent);
  border-color: var(--fil-ui-edge)
}

.path {
  display: flex;
  align-items: center;
  gap: 7px;
  color: #d7d7d7;
  font: 12px/17px Consolas, monospace;
  margin: 10px 0 12px;
  overflow-wrap: anywhere
}

.path svg {
  width: 14px
}

.switch {
  padding: 0;
  background: none !important;
  border: 0;
  gap: 9px;
  justify-content: space-between
}

.switch:after {
  content: '';
  width: 31px;
  height: 18px;
  border-radius: 12px;
  background: radial-gradient(circle at 9px, #dedede 5.7px, transparent 6.5px) #444;
  transition: background-color .2s, transform .25s
}

.switch[aria-checked=true]:after {
  background: radial-gradient(circle at 9px, #161616 5.7px, transparent 6.5px) var(--lime);
  transform: rotateY(180deg)
}

hr {
  margin: 8px 0;
  border: 0;
  border-top: 1px solid var(--fil-ui-hover)
}

.fold {
  display: grid;
  grid-template-rows: 0fr;
  opacity: 0;
  transition: grid-template-rows .32s cubic-bezier(.2, .75, .2, 1), opacity .23s
}

.fold.open {
  grid-template-rows: 1fr;
  opacity: 1
}

.fold>div {
  overflow: hidden;
  min-height: 0
}

.fold .row {
  padding: 3px
}

.fold label {
  width: 96px
}

#adv {
  padding-left: 0
}

#adv svg {
  transition: transform .2s
}

#adv[aria-expanded=true] svg {
  transform: rotate(90deg)
}

figure {
  position: relative;
  background: #090909;
  margin: 7px 0 0;
  border-radius: 8px;
  overflow: hidden;
  height: clamp(180px, 32vh, 285px)
}

img {
  width: 100%;
  height: 100%;
  display: block;
  object-fit: contain
}

figure .split {
  position: absolute;
  inset: auto 0 0;
  padding: 24px 10px 8px;
  background: linear-gradient(transparent, #000b);
  font-size: 12px
}

figure button {
  background: #161616b0;
  border-color: #ffffff33;
  min-height: 26px;
  padding: 0 5px
}

figure .line {
  font-variant-numeric: tabular-nums
}

footer {
  margin-top: 10px
}

footer button {
  height: 34px
}

small {
  display: block;
  text-align: center;
  margin: 11px 0;
  color: #bcbcbc;
  font-size: 12px
}

dialog {
  width: min(375px, 90%);
  background: var(--fil-ui-header);
  border: 1px solid #414141;
  border-radius: 12px;
  color: white
}

dialog::backdrop {
  background: #0009
}

dialog input {
  width: 100%;
  margin: 14px 0
}

#message {
  overflow-wrap: anywhere;
  white-space: pre-line;
  line-height: 1.6
}

#zoom {
  width: 100vw;
  height: 100dvh;
  max-width: none;
  max-height: none;
  background: #090909;
  border: 0;
  border-radius: 0;
  padding: 0
}

#zoom button {
  position: absolute;
  right: 10px;
  top: 10px
}

@media(max-width:430px) {
  .tags {
    margin-left: 0
  }

  .row>label {
    width: 61px
  }

  .bar button {
    padding: 0 4px
  }

  .switch {
    gap: 5px
  }

  .row {
    gap: 4px
  }

  footer button {
    font-size: 12px
  }

  section {
    padding: 0 10px 10px
  }
}

@media(prefers-reduced-motion:reduce) {
  * {
    transition: none !important
  }
}

[hidden] {
  display: none !important
}

.stage {
  display: flex;
  justify-content: center;
  align-items: flex-start;
  gap: 22px;
  padding: 0 16px
}

main {
  margin: 18px 0;
  width: min(460px, 100%)
}

#panel {
  width: 354px;
  max-height: calc(100dvh - 76px);
  position: sticky;
  top: 12px;
  margin: 52px 0 20px;
  display: flex;
  flex-direction: column;
  background: var(--fil-ui-header);
  border: 1px solid var(--fil-ui-line);
  border-radius: 13px;
  box-shadow: 0 18px 48px #0008;
  overflow: hidden
}

#panel header {
  height: 42px;
  flex: none;
  background: var(--fil-ui-panelAlt)
}

#panel footer {
  padding: 11px 13px;
  border-top: 1px solid var(--fil-ui-hover);
  margin: 0
}

.scroll {
  overflow: auto;
  scrollbar-width: thin;
  padding: 0 14px
}

details+details {
  border-top: 1px solid var(--fil-ui-hover)
}

summary {
  display: flex;
  align-items: center;
  gap: 10px;
  list-style: none;
  height: 40px;
  font-weight: 600;
  cursor: pointer
}

summary:after {
  content: "";
  margin-left: auto;
  width: 6px;
  height: 6px;
  border: solid #aaa;
  border-width: 0 1.5px 1.5px 0;
  transform: rotate(-45deg);
  margin-right: 6px
}

details[open] summary:after {
  transform: rotate(45deg);
  border-color: var(--lime)
}

.opts {
  display: grid;
  gap: 5px;
  padding-bottom: 10px;
  color: #c6c6c6
}

.opt {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 30px;
  gap: 6px
}

.opt select {
  width: 50%;
  color: white
}

.opt input[type=range] {
  flex: 1;
  accent-color: var(--lime);
  border: 0;
  padding: 0;
  min-width: 40px;
  height: 22px;
  margin: 0 0 0 10px
}

.opt output {
  min-width: 58px;
  text-align: right;
  font: 13px Consolas, monospace;
  color: var(--lime)
}

.chips {
  display: grid;
  grid-template-columns: repeat(12, 1fr);
  gap: 5px
}

.chip {
  grid-column: span 3;
  font-size: 12px;
  min-height: 27px;
  padding: 0 2px;
  gap: 3px
}

.chip:nth-child(-n+3) {
  grid-column: span 4
}

.chip[aria-pressed=true],
#gear[aria-expanded=true] {
  color: var(--lime);
  background: color-mix(in srgb, var(--lime) 10%, var(--fil-ui-panel));
  border-color: color-mix(in srgb, var(--lime) 32%, var(--fil-ui-panel))
}

.chip[aria-pressed=true]:before {
  content: "✓"
}

#dim {
  margin-right: auto
}

#size {
  margin-right: 6px
}

#gallery figure {
  height: calc(var(--height, 280px) + var(--fil-stretch, 0px))
}

.compact .row {
  margin-bottom: 3px
}

.compact .ports {
  line-height: 17px
}

.compact .path {
  margin: 5px 0
}

@media(max-width:885px) {
  #panel {
    position: fixed;
    inset: 10px 10px auto auto;
    margin: 0;
    max-height: calc(100dvh - 20px);
    max-width: calc(100vw - 20px);
    z-index: 4;
    box-shadow: 0 0 0 100vmax #0009
  }

  .stage {
    gap: 0
  }
}

@media(prefers-reduced-motion:no-preference) {

  #panel,
  details[open] .opts {
    animation: enter .23s ease-out
  }

  @keyframes enter {
    from {
      opacity: 0;
      transform: translateY(-6px)
    }
  }
}

#panel .chip[aria-pressed=true] {
  background: var(--fil-ui-panelAlt);
  color: #ddd;
  border-color: var(--fil-ui-line)
}

#panel .chip[aria-pressed=true]:before {
  color: var(--lime)
}

#panel .chip[aria-pressed=false] {
  background: var(--fil-ui-panel);
  color: var(--fil-ui-muted)
}

.opt input:not([type=range]):not([type=color]) {
  width: 50%
}

.opts {
  overflow: hidden;
  animation: none !important
}

.opts .opt {
  padding: 1px 2px
}

.opt select {
  font-size: 12px
}

.tags .token,
.tags select {
  height: 26px;
  min-height: 26px;
  font-size: 12px
}

.tags .token {
  cursor: grab;
  color: #ddd;
  background: var(--fil-ui-panelAlt)
}

.tags select {
  color: var(--lime);
  padding: 0 4px;
  width: 73px
}

.tags .target {
  outline: 1px solid var(--lime)
}

.recent {
  margin-top: 7px;
  font-size: 12px
}

.recent button {
  padding: 0;
  color: #bbb
}

.recent button:disabled {
  opacity: .65;
  cursor: default
}

#last {
  display: block;
  text-overflow: ellipsis;
  overflow: hidden;
  text-align: left
}

#history {
  flex: none
}

#feedback {
  padding: 8px;
  margin-top: 8px;
  background: var(--fil-ui-tint);
  color: var(--fil-ui-bright);
  border-radius: 6px;
  overflow-wrap: anywhere;
  font-size: 12px
}

#askText,
#items span {
  overflow-wrap: anywhere;
  white-space: pre-line;
  text-align: left
}

#items button {
  width: 100%;
  padding: 6px;
  justify-content: start;
  margin-bottom: 6px
}

#items img {
  width: 46px;
  height: 46px;
  object-fit: cover;
  border-radius: 5px;
  flex: none
}

#items {
  max-height: 60vh;
  overflow: auto
}

.jelly {
  position: relative;
  flex: 1;
  margin-left: 6px;
  height: 32px;
  display: flex;
  align-items: center;
  isolation: isolate
}

.jelly:before {
  content: "";
  position: absolute;
  inset: 14px 0;
  background: linear-gradient(to right, var(--lime) var(--at), #464646 var(--at));
  border-radius: 5px
}

.opt .jelly input {
  margin: 0;
  width: 100%;
  height: 32px;
  opacity: 0;
  cursor: ew-resize;
  z-index: 2;
  touch-action: none
}

.jelly input::-webkit-slider-thumb {
  appearance: none;
  width: 20px;
  height: 20px
}

.jelly:focus-within:has(:focus-visible) {
  outline: 1px solid var(--lime)
}

.drop,
.jelly:after {
  position: absolute;
  left: var(--at);
  background: var(--lime);
  pointer-events: none;
  border-radius: 50%;
  transform: translateX(-50%);
  width: 20px;
  height: 20px
}

.jelly:after {
  content: "";
  width: 16px;
  height: 16px;
  z-index: -1
}

.drop {
  font: 700 10px/20px "Segoe UI";
  color: #111;
  text-align: center;
  transition: transform .32s cubic-bezier(.25, 1.5, .4, 1)
}

.jelly.held .drop {
  transform: translate(-50%, -15px) scale(1.24)
}

.jelly.held:after {
  height: 25px;
  transform: translate(-50%, -5px);
  border-radius: 10px
}

.opts:has(.held) {
  overflow: visible
}

.jelly.held {
  z-index: 5
}

@supports (appearance:base-select) {

  select,
  select::picker(select) {
    appearance: base-select
  }

  select {
    align-items: center;
    display: flex;
    justify-content: space-between
  }

  select::picker(select) {
    background: var(--fil-ui-panelAlt);
    border: 1px solid #444;
    color: #eee;
    padding: 4px;
    border-radius: 8px;
    box-shadow: 0 10px 24px #0008;
    opacity: 0;
    transform: translateY(-6px);
    transition: opacity .18s, transform .18s, display .18s allow-discrete, overlay .18s allow-discrete
  }

  select:open::picker(select) {
    opacity: 1;
    transform: none
  }

  @starting-style {
    select:open::picker(select) {
      opacity: 0;
      transform: translateY(-6px)
    }
  }

  option {
    padding: 7px;
    border-radius: 5px;
    font-size: 13px
  }

  option:checked {
    color: var(--lime)
  }

  option:hover {
    background: var(--fil-ui-hover)
  }

  select::picker-icon {
    font-size: 11px
  }
}

@media(prefers-reduced-motion:reduce) {
  select::picker(select) {
    transition: none
  }
}

.drop {
  width: 24px;
  height: 24px;
  line-height: 24px
}

.tags .token:hover {
  border-color: var(--lime)
}

.jelly:has(.drop) {
  margin-inline: 12px 4px
}

.rubRow {
  display: grid;
  grid-template-columns: 72px minmax(0, 1fr);
  row-gap: 0
}

.rubRow .bar {
  position: relative;
  isolation: isolate;
  touch-action: pan-y;
  user-select: none;
  background: var(--fil-ui-panelAlt);
  border-radius: 12px;
  padding: 4px;
  transition: border-radius .22s
}

.rubRow .bar:before {
  content: "";
  position: absolute;
  pointer-events: none;
  top: 4px;
  bottom: 4px;
  left: var(--a);
  right: var(--b);
  background: var(--lime);
  border-radius: 9px;
  transition: right .33s cubic-bezier(.2, .9, .28, 1.15), left .36s .082s cubic-bezier(.25, .82, .32, 1.17)
}

.rubRow .leftward:before {
  transition: left .33s cubic-bezier(.2, .9, .28, 1.15), right .36s .082s cubic-bezier(.25, .82, .32, 1.17)
}

.rubRow .pull:before {
  transition: left .08s ease-out, right .08s ease-out
}

.rubRow .still:before {
  transition: none
}

.rubRow .bar button,
.rubRow .bar button:hover {
  background: none;
  border: 0;
  position: relative;
  min-height: 29px;
  cursor: grab;
  transition: color .2s;
  transform: none;
  color: #ccc;
  mix-blend-mode: normal
}

.rubRow .bar button.on {
  color: white
}

.rubRow .bar button {
  mix-blend-mode: normal;
  color: #ddd;
  background: none
}

.rubRow .bar button.on,
.rubRow .bar button.on:hover {
  color: #131313;
  background: none
}

.rubRow .pull button {
  cursor: grabbing
}

.rubRow.opened .bar {
  border-radius: 12px 12px 0 0
}

.rubCard {
  grid-column: 2;
  display: grid;
  grid-template-rows: 0fr;
  opacity: 0;
  background: var(--fil-ui-panelAlt);
  border-radius: 0 0 12px 12px;
  transition: grid-template-rows .26s cubic-bezier(.2, .8, .25, 1), opacity .18s
}

.rubCard.expanded {
  grid-template-rows: 1fr;
  opacity: 1
}

.rubCard>div {
  overflow: hidden;
  min-height: 0
}

.rubInside {
  padding: 5px 12px 10px
}

.rubInside strong {
  font-size: 12px;
  color: #ddd
}

.rubBody {
  display: grid;
  gap: 4px
}

.rubBody .opt,
.rubBody .switch {
  font-size: 12px
}

.rubBody.noQuality .opt {
  display: none
}

.rubBody .opt {
  padding-top: 4px
}

@media(max-width:430px) {
  .rubRow {
    grid-template-columns: 61px minmax(0, 1fr)
  }
}

@media(prefers-reduced-motion:reduce) {
  .rubRow .bar:before {
    transition: none
  }
}

.tags svg {
  width: 14px;
  height: 14px;
  color: var(--lime);
  pointer-events: none
}

.tags .token {
  gap: 5px
}

@supports (appearance:base-select) {
  .tags select::picker(select) {
    min-width: 140px;
    padding: 5px
  }

  .tags option {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 8px 11px;
    color: #eee
  }

  .tags option::checkmark {
    display: none
  }

  .tags option[value=""] {
    display: none
  }

  .tags option:hover,
  .tags option:focus {
    background: var(--fil-ui-line);
    color: var(--lime)
  }
}

:host {
  width: 100%;
  pointer-events: auto;
  line-height: normal;
  text-align: left;
  letter-spacing: normal
}

section {
  background: var(--fil-ui-panel);
  border-radius: 11px;
  padding: 10px;
  container-type: inline-size
}

#panel {
  position: fixed;
  inset: 0;
  margin: auto;
  height: fit-content;
  max-height: 90vh;
  padding: 0;
  width: min(356px, 94vw);
  box-shadow: 0 12px 50px #0008
}

#panel:not([open]) {
  display: none
}

#panel::backdrop {
  background: #0004
}

button:disabled {
  opacity: .4;
  cursor: default
}

.tagPlaceholder {
  position: absolute;
  inset: 0;
  display: grid;
  place-items: center;
  font-size: 12px;
  color: #aaa
}

#gallery.empty figure {
  height: calc(90px + var(--fil-stretch, 0px))
}

#gallery.empty figure .split,
#gallery.empty img {
  display: none
}

#feedback {
  user-select: text
}

@container (width < 390px) {
  .tags {
    margin-left: 0
  }

  .switch {
    gap: 4px;
    font-size: 12px
  }

  .row>label {
    width: 61px
  }

  .rubRow {
    grid-template-columns: 61px 1fr
  }

  .bar button {
    padding: 0 3px
  }
}
</style><section>
<div class="row"><label for="preset"><span data-si-text>Preset</span></label><select id="preset"><option value="Generate" data-si-option>Generate</option><option value="Dataset" data-si-option>Dataset</option><option value="Upscale" data-si-option>Upscale</option><option value="Publish" data-si-option>Publish</option></select><button class="flat" id="gear" title="Settings" data-si-attrs="title"><i>gear</i></button></div>
<div class="row" id="saveRootRow" hidden><label for="saveRoot"><span data-si-text>Save root</span></label><select id="saveRoot"></select></div>
<div class="row"><label for="folder"><span data-si-text>Folder</span></label><input id="folder" value="output"><button id="browse" type="button" title="Choose output folder" aria-label="Choose output folder" data-si-attrs="title aria-label"><i>folder</i></button></div>
<div class="row"><label for="pattern"><span data-si-text>Filename</span></label><input id="pattern" value="FiL_{counter}" spellcheck=false></div>
<div class="tags" aria-label="Filename tag order" data-si-attrs="aria-label"></div><div class="path"><i>turn</i><span id="resolved"></span></div>
<div class="row"><label><span data-si-text>Format</span></label><div class="bar"></div></div>
<div class="split"><button class="switch" id="auto" role="switch" aria-checked=true><span data-si-text>Auto save</span></button><button class="switch" id="workflow" role="switch" aria-checked=true><span data-si-text>Save workflow</span></button></div>
<hr><div class="split"><button class="switch" id="preview" role="switch" aria-checked=true><span class="line"><i>eye</i> <span data-si-text>Preview</span></span></button><div class="line" id="viewTools"><button class="flat" id="copy" title="Copy image" aria-label="Copy image" data-si-attrs="title aria-label"><i>copy</i></button><button class="flat" id="expand" title="Full screen" aria-label="Full screen" data-si-attrs="title aria-label"><i>expand</i></button><button class="flat" id="newTab" title="Open original in a new tab" aria-label="Open original in a new tab" data-si-attrs="title aria-label"><i>external</i></button></div></div>
<div class="fold open" id="gallery"><div><figure><div class="tagPlaceholder"><span data-si-text>Run the workflow to preview an image</span></div><img alt="Selected frame" id="photo" data-si-attrs="alt"><div class="split"><span id="dim"></span><span id="size" hidden></span><div class="line"><button id="prev" title="Back" data-si-attrs="title"><i>prev</i></button><span id="idx"></span><button id="next" title="Next" data-si-attrs="title"><i>next</i></button></div></div></figure></div></div>
<footer class="mainActions"><button id="open"><i>folder</i> <span data-si-text>Open folder</span></button><button class="primary" id="save"><i>save</i> <span data-si-text>Save</span></button></footer><div id="feedback" role="status" hidden></div>
<div class="split recent"><button id="last" class="flat" disabled></button><button id="history" class="flat"><i>clock</i><span id="historyLabel"></span></button></div></section><dialog id="panel" aria-label="Save Image Settings" data-si-attrs="aria-label"><header><strong class="line"><i>gear</i> <span data-si-text>Save Image Settings</span></strong><button id="close" class="flat" aria-label="Close" data-si-attrs="aria-label">✕</button></header><div class="scroll"><details open><summary><span data-si-text>Naming</span></summary><div class="opts"><label class="opt"><span data-si-text>Project</span><input id="project" value="Space"></label><label class="opt"><span data-si-text>Model</span><input id="model" value="Flux"></label>
<label class="opt"><span data-si-text>Auto folders</span><select id="autoDir"><option value="" data-si-option>Off</option><option value="{date}" data-si-option>Date</option><option value="{model}" data-si-option>Model</option><option value="{project}" data-si-option>Project</option><option value="{project}/{model}/{date}" data-si-option>Project / Model / Date</option><option value="{date}/{project}/{model}" data-si-option>Date / Project / Model</option></select></label><label class="opt" for="dateStyle"><span data-si-text>Date format</span><select id="dateStyle"><option>YYYY-MM-DD</option><option>DD-MM-YYYY</option><option>MM-DD-YYYY</option></select></label><label class="opt" for="digits"><span data-si-text>Counter digits</span><input type=range id="digits" min="1" max="8" value="4"><output id="digitsVal"></output></label><label class="opt" for="conflict"><span data-si-text>If file exists</span><select id="conflict"><option value="Next counter" data-si-option>Next counter</option><option value="Skip" data-si-option>Skip</option><option value="Overwrite" data-si-option>Overwrite</option></select></label><button class="switch" id="subfolders" role="switch" aria-checked="false"><span data-si-text>Keep subfolders</span></button></div></details><details ><summary><span data-si-text>Image Quality</span></summary><div class="opts"><label class="opt" for="q"><span data-si-text>Quality</span><input type=range id="q" min="1" max="100" value="95"><output id="qVal"></output></label><button class="switch" id="lossWeb" role="switch" aria-checked="false"><span data-si-text>WebP lossless</span></button><button class="switch" id="lossJxl" role="switch" aria-checked="true"><span data-si-text>JPEG XL lossless</span></button><button class="switch" id="print" role="switch" aria-checked="false"><span data-si-text>Print 300 PPI</span></button></div></details><details ><summary><span data-si-text>Metadata</span></summary><div class="opts"><button class="switch" id="civitai" role="switch" aria-checked="false"><span data-si-text>Civitai metadata</span></button><button class="switch" id="txt" role="switch" aria-checked="false"><span data-si-text>Save prompt .txt</span></button><input id="text" placeholder="Optic Scanner · caption" aria-label="Caption" data-si-attrs="placeholder aria-label"><button class="switch" id="meta" role="switch" aria-checked="false"><span data-si-text>Save metadata .json</span></button><button class="switch" id="strip" role="switch" aria-checked="false"><span data-si-text>Remove embedded metadata</span></button></div></details><details><summary><span data-si-text>Preview</span></summary><div class="opts"><label class="opt" for="height"><span data-si-text>Preview height</span><input type=range id="height" min="140" max="500" value="280"><output id="heightVal"></output></label><button class="switch" id="resolution" role="switch" aria-checked="true"><span data-si-text>Show resolution</span></button><button class="switch" id="bytes" role="switch" aria-checked="false"><span data-si-text>Show file size</span></button><button class="switch" id="navigation" role="switch" aria-checked="true"><span data-si-text>Show navigation</span></button></div></details><details><summary><span data-si-text>Visible controls</span></summary><div class="opts"><div class="chips"><button class="chip" aria-pressed="true"><span data-si-text>Open</span></button><button class="chip" aria-pressed="true"><span data-si-text>Copy</span></button><button class="chip" aria-pressed="true"><span data-si-text>Folder</span></button><button class="chip" aria-pressed="true">PNG</button><button class="chip" aria-pressed="true">JPG</button><button class="chip" aria-pressed="true">WEBP</button><button class="chip" aria-pressed="true">JXL</button></div></div></details><details ><summary><span data-si-text>Appearance</span></summary><div class="opts"><label class="opt" for="accent"><span data-si-text>Accent</span><input type="color" id="accent" value="#a4fe1b"></label><button class="switch" id="compact" role="switch" aria-checked="false"><span data-si-text>Compact spacing</span></button></div></details></div><footer><button id="reset"><span data-si-text>Reset defaults</span></button><button class="primary" id="store"></button></footer></dialog><dialog id="details"><strong id="heading"></strong><p id="message"></p><button class="primary" data-close><span data-si-text>OK</span></button></dialog>
<dialog id="ask"><form><strong id="askTitle"></strong><p id="askText"></p><input id="presetName" maxlength="48" placeholder="Preset name" data-si-attrs="placeholder"><div class="split"><button type="button" id="no"><span data-si-text>Cancel</span></button><button class="primary" id="yes"><span data-si-text>OK</span></button></div></form></dialog>
<dialog id="logs"><div class="split"><strong><span data-si-text>Save history</span></strong><button class="flat" data-close>✕</button></div><p><span data-si-text>Current session</span></p><div id="items"></div></dialog>
<dialog id="zoom"><img alt="Full size" data-si-attrs="alt"><button data-close><span data-si-text>Close</span></button></dialog>
${folderPickerMarkup}
`

  const $ = s => root.querySelector(s),
    id = s => root.getElementById(s),
    icons = {
      clock: 'M3 12a9 9 0 1 0 2-6L3 9m0-5v5h5m4-2v6l4 2',
      save: 'M4 3h13l4 4v14H3V3z M8 3v6h8V3M7 21v-8h10v8',
      folder: 'M2 6V4h8l2 3h10v13H2V6z M2 10h20',
      next: 'm9 5 7 7-7 7',
      prev: 'm15 5-7 7 7 7',
      eye: 'M2 12Q12 -3 22 12Q12 27 2 12Z M15 12a3 3 0 1 1-6 0a3 3 0 1 1 6 0',
      copy: 'M8 8h12v13H8z M15 5V3H3v12h2',
      external: 'M14 3h7v7M21 3 10 14M10 5H4v15h15v-6',
      expand: 'M4 10V4h6m4 0h6v6m0 4v6h-6m-4 0H4v-6',
      turn: 'M4 4v9q0 3 3 3h13m-5-5 5 5-5 5',
      image: 'M3 4h18v16H3zM3 17l6-6 5 5 3-3 4 4M16 8h.5v.5H16z',
      gear: 'M4 6h6m4 0h6M4 12h10m4 0h2M4 18h2m4 0h10M10 4h4v4h-4zM14 10h4v4h-4zM6 16h4v4H6z'
    }
  root.querySelectorAll('i').forEach(i => i.outerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="' + icons[i.textContent] + '"/></svg>')
  const pattern = id('pattern'),
    folder = id('folder'),
    photo = id('photo')
  const rootSelect = id('saveRoot')
  const recentFolders = new Map()
  let saveRoot = output
  let saveRoots = [{ id: output, label: output, path: '' }]

  function refreshRoots() {
    id('saveRootRow').hidden = saveRoots.length < 2 && saveRoot === output
    rootOptions(rootSelect, saveRoots, saveRoot, l)
  }

  function rootPath(rootId) {
    if (rootId === output) return output
    const root = saveRoots.find(item => item.id === rootId)
    return (root?.path || rootId).replace(/\\/g, '/').replace(/\/+$/, '')
  }

  function folderPath() {
    const value = folder.value.trim()
    if (saveRoot === output || /^(?:[a-z]:|[/\\])/i.test(value)) {
      return (value || output).replace(/[/\\]+$/, '')
    }
    const relative = value.replace(/^output(?:[/\\]|$)/i, '').replace(/\\/g, '/').replace(/\/+$/, '')
    return relative ? rootPath(saveRoot) + '/' + relative : rootPath(saveRoot)
  }

  function chooseRoot(next, path = recentFolders.get(next) || output) {
    recentFolders.set(saveRoot, folder.value)
    saveRoot = next
    folder.value = path
    refreshRoots()
    update()
  }

  rootSelect.onchange = () => chooseRoot(rootSelect.value)
  root.addEventListener('click', e => {
    if (e.target.closest('[data-close]')) e.target.closest('dialog').close()
  })
  let frames = [],
    pos = 0,
    fmt = 'PNG',
    drag = null,
    viewOriginal
  const checked = k => id(k).getAttribute('aria-checked') === 'true',
    set = (k, v) => id(k).setAttribute('aria-checked', v)

  function fold(k, v) {
    id(k).classList.toggle('open', v);
    id(k).inert = !v
  }

  function pathKey(cfg) {
    return JSON.stringify([cfg.root || output, cfg.folder, cfg.autoDir, cfg.pattern, cfg.digits, cfg.fmt, cfg.model, cfg.project, cfg.dateStyle, cfg.subfolders])
  }

  function update() {
    const source = frames[pos]
    const sourceName = source ? (source.name || 'Image').replace(/\\/g, '/').replace(/\.(png|jpe?g|webp|jxl)$/i, '') : '{input}'
    const tokens = {
      project: clean(id("project").value) || "Project",
      model: clean(id("model").value) || "Model",
      date: formatDate(),
      seed: (source ? (source.seed ?? 'unknown') : '{seed}'),
      size: photo.naturalWidth ? photo.naturalWidth + 'x' + photo.naturalHeight : '{size}',
      input: checked('subfolders') ? sourceName : clean(sourceName),
      counter: String(pos + 1).padStart(+id('digits').value, '0'),
      batch: pos + 1
    }
    const render = s => s.replace(/\{(\w+)\}/g, (a, b) => tokens[b] ?? a)
    id('resolved').textContent = render(folderPath() + '/' + (id('autoDir').value ? id('autoDir').value + '/' : '') + (pattern.value.trim() || 'Image')) + '.' + fmt.toLowerCase()
    if (source?.path && (source.root_id || output) === saveRoot && source.pathKey === pathKey(settings())) {
      id('resolved').textContent = rootPath(saveRoot) + '/' + source.path
    }
    id('workflow').disabled = ['JPG', 'JXL'].includes(fmt)
    refreshWorkflowTitle()
    drawTags()
    for (const b of $('.bar').children) b.classList.toggle('on', b.textContent === fmt)
    id('text').hidden = !checked('txt');
    persist()
  }

  function show(i) {
    if (!frames.length) return
    pos = (i + frames.length) % frames.length
    const f = frames[pos]
    if (photo.getAttribute('src') !== f.src) photo.src = f.src
    id('open').disabled = !f.lastSaved && f.status !== 'saved'
    id('size').textContent = f.bytes ? (f.bytes / 1024).toFixed(1) + ' KB' : ''
    id('idx').textContent = (pos + 1) + ' / ' + frames.length
    update()
  }
  photo.onload = () => {
    id('dim').textContent = photo.naturalWidth + ' × ' + photo.naturalHeight;
    update();
    if (!matchMedia('(prefers-reduced-motion:reduce)').matches) photo.animate([{
      opacity: .4
    }, {
      opacity: 1
    }], {
      duration: 220
    })
  }
  for (const name of ['PNG', 'JPG', 'WEBP', 'JXL']) {
    let b = document.createElement('button');
    b.textContent = name;
    b.onclick = () => {
      fmt = name;
      update()
    };
    $('.bar').append(b)
  }

  function formatDate() {
    const [YYYY, MM, DD] = new Date().toLocaleDateString('sv-SE').split('-')
    return id('dateStyle').value.replace(/YYYY|MM|DD/g, k => ({
      YYYY,
      MM,
      DD
    })[k])
  }
  const chips = [...root.querySelectorAll('.chip')],
    formats = [...$('.bar').children],
    switches = [...root.querySelectorAll('.switch')]
  const keys = ['folder', 'pattern', 'dateStyle', 'digits', 'conflict', 'q', 'height', 'accent', 'project', 'model', 'autoDir']

  function snapshot() {
    return {
      values: keys.map(k => id(k).value),
      flags: switches.map(b => checked(b.id)),
      visible: chips.map(b => b.getAttribute('aria-pressed')),
      root: saveRoot,
      fmt
    }
  }

  function restore(s) {
    keys.forEach((k, i) => id(k).value = s.values[i])
    switches.forEach((b, i) => set(b.id, s.flags[i]))
    chips.forEach((b, i) => b.setAttribute('aria-pressed', s.visible[i]))
    saveRoot = typeof s.root === 'string' && s.root ? s.root : output
    refreshRoots()
    fmt = s.fmt;
    sync()
  }

  function sync() {
    fold('gallery', checked('preview'));
    id('viewTools').style.visibility = checked('preview') ? 'visible' : 'hidden'
    for (const slider of root.querySelectorAll('input[type=range]')) slider.paint?.()
    id('dim').hidden = !checked('resolution');
    id('size').hidden = !checked('bytes');
    id('idx').parentElement.hidden = !checked('navigation')
    for (const k of ['height', 'digits', 'q']) id(k + 'Val').textContent = k === 'digits' ? '1'.padStart(+id(k).value, '0') : id(k).value + (k === 'height' ? ' px' : '')
    host.style.setProperty('--height', id('height').value + 'px')
    // The original lime is the saved default. Keep explicit per-node overrides.
    if (id('accent').value === '#a4fe1b') host.style.removeProperty('--lime')
    else host.style.setProperty('--lime', id('accent').value)
    host.classList.toggle('compact', checked('compact'));
    [id('newTab'), id('copy'), id('open'), ...formats].forEach((b, i) => b.hidden = chips[i].getAttribute('aria-pressed') === 'false')
    if (formats.find(b => b.textContent === fmt).hidden) fmt = formats.find(b => !b.hidden).textContent
    update()
  }
  for (const b of switches) b.onclick = () => {
    const v = !checked(b.id);
    set(b.id, v)
    if (v && ['embed', 'workflow', 'civitai'].includes(b.id)) set('strip', false)
    if (v && b.id === 'strip') {
      set('workflow', false);
      set('civitai', false)
    }
    sync()
  }
  chips.forEach((b, i) => b.onclick = () => {
    const on = b.getAttribute('aria-pressed') === 'true'
    if (on && i >= 3 && formats.filter(f => !f.hidden).length === 1) return
    b.setAttribute('aria-pressed', !on);
    sync()
  })
  for (const k of keys.slice(2)) id(k).oninput = sync

  function panel(v) {
    if (v) root.querySelector('.rubCard.expanded button.flat')?.click()
    const dlg = id('panel')
    if (v) {
      const r = host.getBoundingClientRect()
      const left = r.right + 16 + 356 < innerWidth ? r.right + 16 : r.left > 376 ? r.left - 372 : (innerWidth - 356) / 2
      dlg.style.marginLeft = Math.max(6, left) + 'px'
      dlg.showModal()
    } else dlg.close()
    id('gear').setAttribute('aria-expanded', v)
  }
  id('gear').onclick = () => panel(true)
  id('panel').onclose = () => id('gear').setAttribute('aria-expanded', false)
  id('close').onclick = () => panel(false)
  id('panel').onclick = e => {
    if (e.target !== id('panel')) return;
    const r = id('panel').getBoundingClientRect();
    if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) panel(false)
  }
  id('copy').onclick = async () => {
    try {
      await photo.decode();
      const c = document.createElement('canvas');
      c.width = photo.naturalWidth;
      c.height = photo.naturalHeight;
      c.getContext('2d').drawImage(photo, 0, 0)
      await navigator.clipboard.write([new ClipboardItem({
        'image/png': await new Promise(r => c.toBlob(r))
      })])
      info(() => l("Copied"), () => l("Image copied to the clipboard"))
    } catch {
      info(() => l("Copy unavailable"), () => l("Open the original in a new tab and copy it from the browser menu."))
    }
  }
  const defaults = snapshot(),
    storageKey = 'fil-save-image-presets-v3'
  id('reset').onclick = () => {
    id('preset').selectedIndex = 0;
    restore(defaults)
  }
  folder.oninput = pattern.oninput = update
  id('preset').onchange = e => {
    let n = e.target.selectedIndex;
    if (n >= 4) {
      restore(saved[n - 4].state);
      return;
    }
    folder.value = 'output/' + ['Space', 'Dataset', 'Upscale', 'Publish'][n];
    pattern.value = ['Orbit_{seed}_{counter}', '{input}_{counter}', '{input}_{size}', '{date}_{counter}'][n];
    fmt = ['PNG', 'PNG', 'WEBP', 'JPG'][n];
    set('txt', n === 1);
    set('workflow', n !== 3);
    set('strip', false);
    chips[3 + formats.findIndex(b => b.textContent === fmt)].setAttribute('aria-pressed', true);
    sync()
  }
  id('prev').onclick = () => show(pos - 1);
  id('next').onclick = () => show(pos + 1)
  id('newTab').onclick = () => {
    if (frames[pos]) window.open(frames[pos].src, '_blank', 'noopener,noreferrer')
  }

  function info(title, msg) {
    paintInfo = () => {
      id('heading').textContent = title()
      id('message').textContent = msg()
    }
    paintInfo()
    id('details').showModal()
  }
  const clean = s => s.trim().replace(/[\\/:*?"<>|]/g, '_')
  const tagPaths = {
    Seed: 'M12 21v-7C12 7 18 4 22 4c0 6-3 10-10 10M12 17C5 17 2 13 2 8c6 0 10 3 10 9',
    Counter: 'M10 3 6 21M18 3l-4 18M4 9h17M3 15h17',
    Date: 'M4 5h16v16H4zM8 3v4m8-4v4M4 10h16M8 14h2m4 0h2M8 17h2',
    Size: 'M4 11V4h7M4 4l16 16M13 20h7v-7',
    Input: 'M13 4h7v16h-7M3 12h12M10 7l5 5-5 5',
    Batch: 'M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5',
    Project: 'M3 5h7l2 3h9v12H3zM3 11h18',
    Model: 'M12 2 3 7v10l9 5 9-5V7zM3 7l9 5 9-5M12 12v10'
  }

  function tagIcon(name) {
    const icon = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
    icon.setAttribute('viewBox', '0 0 24 24')
    icon.setAttribute('aria-hidden', 'true')
    const path = document.createElementNS(icon.namespaceURI, 'path')
    path.setAttribute('d', tagPaths[name])
    icon.append(path)
    return icon
  }
  const tagNames = ['Seed', 'Counter', 'Date', 'Size', 'Input', 'Batch', 'Project', 'Model']
  let lastPattern = null

  function drawTags() {
    if (pattern.value === lastPattern) return
    lastPattern = pattern.value
    const box = $('.tags'),
      pieces = lastPattern.split(/(\{[a-z]+\})/g).filter(Boolean),
      active = []
    box.replaceChildren()

    function move(i, j) {
      const next = active.map(x => x.tag)
      next.splice(j, 0, next.splice(i, 1)[0])
      active.forEach((x, n) => pieces[x.index] = next[n])
      pattern.value = pieces.join('');
      update()
    }
    pieces.forEach((tag, index) => {
      const name = tagNames.find(n => tag === '{' + n.toLowerCase() + '}')
      if (!name) return
      const i = active.length;
      active.push({
        tag,
        index
      })
      const b = document.createElement('button')
      b.className = 'token';
      b.draggable = true;
      b.dataset.token = name
      b.append(tagIcon(name), document.createTextNode(''))
      b.onclick = () => {
        pieces[index] = '';
        if (pieces[index - 1]?.endsWith('_')) pieces[index - 1] = pieces[index - 1].slice(0, -1);
        else if (pieces[index + 1]?.startsWith('_')) pieces[index + 1] = pieces[index + 1].slice(1);
        pattern.value = pieces.join('');
        update()
      }
      b.onkeydown = e => {
        if (!['ArrowLeft', 'ArrowRight'].includes(e.key)) return;
        e.preventDefault();
        let j = i + (e.key === 'ArrowLeft' ? -1 : 1);
        if (active[j]) {
          move(i, j);
          box.children[j].focus()
        }
      }
      b.ondragstart = e => {
        drag = i;
        e.dataTransfer.setData('text/plain', tag)
      }
      b.ondragend = () => drag = null
      b.ondragover = e => {
        e.preventDefault();
        b.classList.add('target')
      }
      b.ondragleave = () => b.classList.remove('target')
      b.ondrop = e => {
        e.preventDefault();
        b.classList.remove('target');
        if (drag != null) move(drag, i);
        drag = null
      }
      box.append(b)
    })
    const add = document.createElement('select');
    add.add(new Option('', ''))
    tagNames.filter(n => !active.some(x => x.tag === '{' + n.toLowerCase() + '}')).forEach(n => {
      const opt = new Option(n, n.toLowerCase())
      opt.prepend(tagIcon(n))
      add.add(opt)
    })
    add.onchange = () => {
      if (add.value) {
        pattern.value += (pattern.value && !pattern.value.endsWith('_') ? '_' : '') + '{' + add.value + '}';
        update()
      }
    }
    if (add.length > 1) box.append(add)
    refreshTags()
  }
  const ask = (title, msg, action, initial = null) => new Promise(resolve => {
    const dlg = id('ask'),
      input = id('presetName')
    paintAsk = () => {
      id('askTitle').textContent = title()
      id('askText').textContent = msg()
      id('yes').textContent = action()
    }
    paintAsk()
    input.hidden = initial === null;
    input.value = initial || '';
    input.required = !input.hidden
    dlg.returnValue = 'cancel';
    id('no').onclick = () => dlg.close('cancel')
    $('#ask form').onsubmit = e => {
      e.preventDefault();
      if (input.hidden || input.value.trim()) dlg.close('ok')
    }
    dlg.onclose = () => resolve(dlg.returnValue === 'ok' ? (input.hidden ? true : input.value.trim()) : false)
    dlg.showModal();
    if (input.hidden) id('no').focus();
    else input.select()
  })
  let saved = []
  try {
    saved = JSON.parse(localStorage.getItem(storageKey) || '[]')
    const old = JSON.parse(localStorage.getItem('fil-save-image-demo-v2') || 'null')
    if (!saved.length && old) {
      old.values.push('Space', 'Flux', '');
      old.flags = old.flags.filter((_, i) => ![7, 12].includes(i));
      saved.push({
        name: 'My preset',
        state: old
      })
    }
  } catch {}

  function list() {
    while (id('preset').length > 4) id('preset').remove(4);
    saved.forEach((item, i) => id('preset').add(new Option(item.name, 'user' + i)))
  }
  list()
  id('store').onclick = async () => {
    const n = id('preset').selectedIndex - 4
    const name = await ask(() => l("Save preset"), () => l("Stored in this browser"), () => l("Save"), saved[n]?.name || '')
    if (!name) return
    let i = saved.findIndex(x => x.name.toLowerCase() === name.toLowerCase())
    if (i !== -1 && !await ask(() => l("Replace preset?"), () => name, () => l("Replace"))) return
    if (i === -1) i = saved.length
    const next = saved.slice();
    next[i] = {
      name,
      state: snapshot()
    }
    try {
      localStorage.setItem(storageKey, JSON.stringify(next));
      saved = next;
      list();
      id('preset').selectedIndex = i + 4;
      clearTimeout(presetNotice)
      presetNotice = setTimeout(() => {
        presetNotice = null
        refreshStore()
      }, 1250)
      refreshStore()
    } catch {
      info(() => l("Error"), () => l("The browser could not save the preset"))
    }
  }
  const historyList = []

  function status(s) {
    id('feedback').hidden = false;
    feedback = s
    id('feedback').textContent = s()
  }

  function presetName(option) {
    return option?.dataset.siOption != null ? option.value : option?.text
  }

  function settings() {
    const cfg = {
      fmt,
      visible: chips.map(b => b.getAttribute('aria-pressed') === 'true'),
      preset: presetName(id('preset').selectedOptions[0])
    }
    for (const k of [...keys, 'text']) cfg[k] = id(k).type === 'range' ? Number(id(k).value) : id(k).value
    for (const b of switches) cfg[b.id] = checked(b.id)
    if (saveRoot !== output) cfg.root = saveRoot
    return cfg
  }

  function persist() {
    if (!ready) return
    const next = JSON.stringify(settings())
    if (widget.value === next) return
    widget.value = next
    node.graph?.change()
  }

  function loadState() {
    ready = false
    let cfg = {}
    try {
      cfg = JSON.parse(widget.value) || {}
    } catch {}
    recentFolders.clear()
    saveRoot = typeof cfg.root === 'string' && cfg.root ? cfg.root : output
    folder.value = output
    for (const k of [...keys, 'text'])
      if (cfg[k] != null) id(k).value = cfg[k]
    for (const b of switches)
      if (typeof cfg[b.id] === 'boolean') set(b.id, cfg[b.id])
    if (formats.some(b => b.textContent === cfg.fmt)) fmt = cfg.fmt
    chips.forEach((b, i) => b.setAttribute('aria-pressed', String(cfg.visible?.[i] !== false)))
    if (!chips.slice(3).some(b => b.getAttribute('aria-pressed') === 'true')) chips[3].setAttribute('aria-pressed', 'true')
    id('preset').selectedIndex = Math.max(0, Array.from(id('preset').options).findIndex(o => presetName(o) === cfg.preset))
    refreshRoots()
    sync();
    ready = true;
    persist()
  }

  function record(f) {
    const savedPath = f.root_id && f.root_id !== output ? rootPath(f.root_id) + '/' + f.path : f.path
    if (f.status !== 'saved') {
      status(() => f.status === 'skipped' ? l("Skipped") + ' · ' + savedPath : l("The file already exists. Click Save to replace it."));
      return
    }
    f.lastSaved = true
    historyList.unshift({
      ...f,
      path: savedPath,
      time: new Date().toLocaleTimeString(),
      size: (f.bytes / 1024).toFixed(1) + ' KB'
    })
    if (historyList.length > 100) historyList.pop()
    refreshHistory()
    id('last').disabled = false;
    id('last').textContent = '↗ ' + f.path.split('/').pop();
    id('last').title = savedPath
    status(() => '✓ ' + savedPath + ' · ' + historyList[0].size)
  }

  function results(items) {
    if (!items?.length) return
    if (items.length === frames.length && items.every((frame, i) => frame.token === frames[i].token)) return
    frames = items.map(f => ({
      ...f,
      pathKey: pathKey(settings()),
      src: imageUrl({
        filename: f.filename,
        subfolder: f.subfolder || '',
        type: f.type
      })
    }))
    $('.tagPlaceholder').hidden = true
    id('gallery').classList.remove('empty')
    id('feedback').hidden = true
    for (const f of frames)
      if (f.status !== 'preview') record(f)
    for (const k of ['save', 'copy', 'expand', 'newTab', 'open']) id(k).disabled = false
    show(0)
  }
  async function post(action, payload) {
    const resp = await fetchComfy(saveImageApi + action, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify(payload)
    })
    const data = await resp.json()
    if (action === 'save' && resp.status === 409 && !payload.confirm) {
      if (await ask(() => l("Replace file?"), () => data.path || l("A file with this name already exists."), () => l("Replace"))) return post(action, {
        ...payload,
        confirm: true
      })
      return null
    }
    if (!resp.ok) throw Error(data.error || 'The action failed')
    return data
  }
  const folderPicker = setupFolderPicker(root, l, payload => post('folders', payload), (selected, rootId) => {
    if (ready) chooseRoot(rootId, selected)
  })
  id('browse').onclick = () => folderPicker.open(folder.value, saveRoot, saveRoots, recentFolders)
  id('open').onclick = async () => {
    try {
      await post('open', {
        token: frames[pos].token
      })
    } catch (e) {
      info(() => l("Folder"), () => l(e.message))
    }
  }
  id('save').onclick = async () => {
    const frame = frames[pos]
    if (!frame) return
    id('save').disabled = true
    try {
      const cfg = settings()
      const result = await post('save', {
        token: frame.token,
        settings: { ...cfg, root: cfg.root || output },
        confirm: false
      })
      if (result) {
        Object.assign(frame, result, {
          pathKey: pathKey(cfg)
        });
        record(frame);
        if (frames[pos] === frame) show(pos)
      }
    } catch (e) {
      info(() => l("Could not save image"), () => l(e.message))
    } finally {
      id('save').disabled = false
    }
  }

  function viewItem(item) {
    if (!item) return;
    viewOriginal(item.src)
  }
  id('last').onclick = () => viewItem(historyList[0])
  id('history').onclick = () => {
    const items = id('items');
    items.replaceChildren()
    refreshHistory()
    for (const x of historyList) {
      const b = document.createElement('button'),
        img = new Image(),
        label = document.createElement('span')
      img.src = x.src;
      label.textContent = x.path + '\n' + x.time + ' · ' + x.size;
      b.append(img, label)
      b.onclick = () => {
        id('logs').close();
        viewItem(x)
      }
      items.append(b)
    }
    id('logs').showModal()
  }
  const motion = () => !matchMedia('(prefers-reduced-motion:reduce)').matches
  for (const d of root.querySelectorAll('details')) {
    const summary = d.querySelector('summary'),
      opts = d.querySelector('.opts')
    let anim
    summary.onclick = e => {
      e.preventDefault()
      const opening = !d.open || d.classList.contains('closing')
      const from = opts.getBoundingClientRect().height
      anim?.cancel();
      d.open = true;
      d.classList.toggle('closing', !opening)
      const done = () => {
        d.open = opening;
        d.classList.remove('closing')
      }
      if (!motion()) return done()
      anim = opts.animate([{
        height: (opening ? 0 : from) + 'px',
        opacity: opening ? 0 : 1
      }, {
        height: (opening ? opts.scrollHeight : 0) + 'px',
        opacity: opening ? 1 : 0
      }], {
        duration: 220,
        easing: 'cubic-bezier(.22,.8,.28,1)'
      })
      anim.onfinish = done
    }
  }
  for (const r of root.querySelectorAll('input[type=range]')) {
    const wrap = document.createElement('span'),
      tip = document.createElement('span')
    wrap.className = 'jelly';
    tip.className = 'drop';
    r.before(wrap);
    wrap.append(r, tip)
    const paint = () => {
      const pct = (r.value - r.min) / (r.max - r.min);
      wrap.style.setProperty('--at', 'calc(' + pct * 100 + '% + ' + (1 - 2 * pct) * 10 + 'px)');
      tip.textContent = r.value
    }
    r.addEventListener('input', paint);
    r.onpointerdown = e => {
      r.setPointerCapture(e.pointerId);
      wrap.classList.add('held')
    }
    r.onlostpointercapture = () => wrap.classList.remove('held')
    r.paint = paint;
    paint()
  }


  sync()

  ;;
  (() => {
    const dialog = root.getElementById('zoom');
    const preview = root.getElementById('photo');
    const expand = root.getElementById('expand');
    dialog.setAttribute('aria-label', 'Image viewer');
    dialog.dataset.siAttrs = 'aria-label';

    const style = document.createElement('style');
    style.textContent = `
    #zoom{position:fixed;inset:0;width:100vw;height:100dvh;max-width:none;max-height:none;margin:0;padding:0;background:#0a0a0a}
    #zoom[open]{display:grid;grid-template-rows:auto minmax(0,1fr)}
    #zoom .viewer-bar{display:flex;align-items:center;gap:6px;flex-wrap:wrap;padding:9px 10px;background:var(--fil-ui-header)}
    #zoom .viewer-bar button{position:static;min-height:34px;padding:0 10px}
    #zoom .viewer-bar button[aria-pressed=true]{color:var(--lime,var(--fil-ui-accent));border-color:currentColor}
    #zoom .viewer-bar button:disabled{opacity:.45;cursor:default}
    #zoom .viewer-spacer{flex:1}
    #zoom .viewer-scale{min-width:50px;text-align:center;color:#ddd;font:12px Consolas,monospace}
    #zoom .viewer-stage{display:grid;grid-template:100% / 100%;place-items:center;overflow:hidden;touch-action:none;user-select:none;outline-offset:-2px}
    #zoom .viewer-stage[data-pan=true]{cursor:grab}
    #zoom .viewer-stage[data-drag=true]{cursor:grabbing}
    #zoom .viewer-stage img{width:auto;height:auto;max-width:none;max-height:none;grid-area:1/1;pointer-events:none}
    #zoom .viewer-caption{grid-area:1/1;z-index:1;align-self:end;margin:0 8px 10px;padding:5px 9px;border-radius:6px;background:#151515dc;color:#ddd;pointer-events:none;font:12px Consolas,monospace}
    #zoom .viewer-caption[hidden],#zoom .viewer-stage img[hidden]{display:none}
    #photo{cursor:zoom-in}
    @media(max-width:480px){
      #zoom .viewer-bar{padding:7px;gap:4px}
      #zoom .viewer-bar button{min-height:38px;padding:0 7px}
      #zoom .viewer-scale{min-width:39px}
    }
  `;
    root.append(style);
    dialog.innerHTML = `
    <div class="viewer-bar" aria-label="Viewer controls" data-si-attrs="aria-label">
      <button type="button" data-action="previous" title="Previous frame" aria-label="Previous frame" data-si-attrs="title aria-label">‹</button>
      <button type="button" data-action="next" title="Next frame" aria-label="Next frame" data-si-attrs="title aria-label">›</button>
      <span class="viewer-spacer"></span>
      <button type="button" data-action="out" title="Zoom out" aria-label="Zoom out" data-si-attrs="title aria-label">−</button>
      <output class="viewer-scale"></output>
      <button type="button" data-action="in" title="Zoom in" aria-label="Zoom in" data-si-attrs="title aria-label">+</button>
      <button type="button" data-action="actual" title="Actual size" aria-pressed="false" data-si-attrs="title">100%</button>
      <button type="button" data-action="fit" title="Fit to screen" aria-pressed="true" data-si-attrs="title"><span data-si-text>Fit</span></button>
      <button type="button" data-action="close" title="Close (Esc)" aria-label="Close" data-si-attrs="title aria-label">✕</button>
    </div>
    <div class="viewer-stage" tabindex="0" aria-label="Scroll or pinch to zoom the image" data-si-attrs="aria-label">
      <img alt="Original image" draggable="false" hidden data-si-attrs="alt">
      <div class="viewer-caption" aria-live="polite"></div>
    </div>`;

    const bar = dialog.querySelector('.viewer-bar');
    const stage = dialog.querySelector('.viewer-stage');
    const picture = stage.querySelector('img');
    const caption = stage.querySelector('.viewer-caption');
    const readout = bar.querySelector('.viewer-scale');
    const button = action => bar.querySelector(`[data-action="${action}"]`);
    let galleryMode = false;
    let fitMode = true;
    let scale = 1;
    let x = 0;
    let y = 0;
    let returnFocus = null;
    let loadId = 0;
    const pointers = new Map();

    function fittedScale() {
      return Math.min(stage.clientWidth / picture.naturalWidth, stage.clientHeight / picture.naturalHeight);
    }

    function paint() {
      if (picture.hidden) return;
      if (fitMode) scale = fittedScale();
      const width = picture.naturalWidth * scale;
      const height = picture.naturalHeight * scale;
      const maxX = Math.max(0, (width - stage.clientWidth) / 2);
      const maxY = Math.max(0, (height - stage.clientHeight) / 2);
      x = Math.max(-maxX, Math.min(maxX, x));
      y = Math.max(-maxY, Math.min(maxY, y));
      picture.style.transform = `translate(${x}px,${y}px) scale(${scale})`;
      stage.dataset.pan = String(maxX > 0 || maxY > 0);
      readout.textContent = `${Math.round(scale * 100)}%`;
      button('actual').setAttribute('aria-pressed', String(!fitMode && scale === 1));
      button('fit').setAttribute('aria-pressed', String(fitMode));
    }

    function fit() {
      fitMode = true;
      x = y = 0;
      paint();
    }

    function zoomTo(target, point) {
      if (picture.hidden) return;
      const fitted = fittedScale();
      const next = Math.max(Math.min(fitted, 1) / 2, Math.min(Math.max(8, fitted * 4), target));
      if (point) {
        const bounds = stage.getBoundingClientRect();
        const anchorX = point.x - bounds.left - bounds.width / 2;
        const anchorY = point.y - bounds.top - bounds.height / 2;
        x = anchorX + (x - anchorX) * next / scale;
        y = anchorY + (y - anchorY) * next / scale;
      } else {
        x = y = 0;
      }
      fitMode = false;
      scale = next;
      paint();
    }

    function display(src) {
      const currentLoad = ++loadId;
      picture.hidden = true;
      caption.dataset.message = "Loading…";
      caption.textContent = l(caption.dataset.message);
      readout.textContent = '—';
      picture.src = src;
      picture.decode().then(() => {
        if (currentLoad !== loadId || !dialog.open) return;
        picture.hidden = false;
        delete caption.dataset.message;
        caption.textContent = `${picture.naturalWidth} × ${picture.naturalHeight}${galleryMode ? ` · ${pos + 1} / ${frames.length}` : ''}`;
        fit();
      }, () => {
        if (currentLoad !== loadId) return;
        caption.dataset.message = "Could not open image";
        caption.textContent = l(caption.dataset.message);
      });
    }

    function openViewer(src, withGallery) {
      if (!src) return;
      galleryMode = withGallery;
      button('previous').hidden = button('next').hidden = !withGallery || frames.length < 2;
      if (!dialog.open) {
        returnFocus = root.activeElement;
        dialog.showModal();
        stage.focus({
          preventScroll: true
        });
      }
      display(src);
    }

    function shift(step) {
      if (!galleryMode || frames.length < 2) return;
      show(pos + step);
      display(frames[pos].src);
    }

    function centeredPoint() {
      const bounds = stage.getBoundingClientRect();
      return {
        x: bounds.left + bounds.width / 2,
        y: bounds.top + bounds.height / 2
      };
    }

    bar.addEventListener('click', event => {
      switch (event.target.closest('button')?.dataset.action) {
        case 'previous':
          shift(-1);
          break;
        case 'next':
          shift(1);
          break;
        case 'out':
          zoomTo(scale / 1.25, centeredPoint());
          break;
        case 'in':
          zoomTo(scale * 1.25, centeredPoint());
          break;
        case 'actual':
          zoomTo(1);
          break;
        case 'fit':
          fit();
          break;
        case 'close':
          dialog.close();
          break;
      }
    });

    dialog.addEventListener('keydown', event => {
      switch (event.key) {
        case 'Escape':
          dialog.close();
          break;
        case 'ArrowLeft':
          shift(-1);
          break;
        case 'ArrowRight':
          shift(1);
          break;
        case '+':
        case '=':
          zoomTo(scale * 1.25, centeredPoint());
          break;
        case '-':
          zoomTo(scale / 1.25, centeredPoint());
          break;
        case '1':
          zoomTo(1);
          break;
        case '0':
          fit();
          break;
        default:
          return;
      }
      event.preventDefault();
    });

    dialog.addEventListener('close', () => {
      pointers.clear();
      stage.dataset.drag = 'false';
      returnFocus?.focus({
        preventScroll: true
      });
    });

    stage.addEventListener('wheel', event => {
      event.preventDefault();
      zoomTo(scale * (event.deltaY < 0 ? 1.18 : 1 / 1.18), {
        x: event.clientX,
        y: event.clientY
      });
    }, {
      passive: false
    });

    stage.addEventListener('pointerdown', event => {
      if (event.button !== 0 || picture.hidden) return;
      pointers.set(event.pointerId, {
        x: event.clientX,
        y: event.clientY
      });
      stage.setPointerCapture(event.pointerId);
      stage.dataset.drag = stage.dataset.pan;
    });

    stage.addEventListener('pointermove', event => {
      const before = pointers.get(event.pointerId);
      if (!before) return;
      const after = {
        x: event.clientX,
        y: event.clientY
      };
      if (pointers.size === 1) {
        x += after.x - before.x;
        y += after.y - before.y;
        paint();
      } else if (pointers.size === 2) {
        const other = [...pointers.entries()].find(([key]) => key !== event.pointerId)[1];
        const distance = value => Math.hypot(value.x - other.x, value.y - other.y);
        const oldDistance = distance(before);
        const midpoint = {
          x: (after.x + other.x) / 2,
          y: (after.y + other.y) / 2
        };
        x += (after.x - before.x) / 2;
        y += (after.y - before.y) / 2;
        if (oldDistance > 0) zoomTo(scale * distance(after) / oldDistance, midpoint);
      }
      pointers.set(event.pointerId, after);
    });

    function release(event) {
      pointers.delete(event.pointerId);
      stage.dataset.drag = String(pointers.size > 0 && stage.dataset.pan === 'true');
    }

    stage.addEventListener('lostpointercapture', release);
    stage.addEventListener('pointercancel', release);
    observeSize(() => {
      if (dialog.open) paint();
    }).observe(stage);

    expand.onclick = () => openViewer(preview.src, true);
    preview.addEventListener('dblclick', expand.onclick);
    viewOriginal = src => openViewer(src, false);
  })();



  ;
  (() => {
    const bar = $('.bar'),
      row = bar.parentElement
    bar.setAttribute('role', 'group')
    bar.setAttribute('aria-label', 'Image format')
    bar.dataset.siAttrs = 'aria-label'
    row.classList.add('rubRow')
    const panel = document.createElement('div')
    panel.className = 'rubCard'
    panel.id = 'formatOptions'
    panel.innerHTML = `<div><div class="rubInside"><div class="split"><strong></strong><button class="flat" aria-label="Collapse" data-si-attrs="aria-label">✕</button></div><div class="rubBody"></div></div></div>`
    row.append(panel)
    const slots = new Map()
    for (const k of ['q', 'print', 'lossWeb', 'lossJxl']) {
      const control = k === 'q' ? id(k).parentElement.closest('label') : id(k)
      const mark = document.createComment(k)
      control.before(mark);
      slots.set(k, {
        control,
        mark
      })
    }
    let expanded = false,
      current = '',
      last = 0,
      gesture = null
    const active = () => formats.find(b => b.textContent === fmt)
    const visible = () => formats.filter(b => !b.hidden && !b.disabled)
    const body = panel.querySelector('.rubBody')

    function card(open) {
      expanded = open
      if (open || !body.children.length || root.querySelector('#gear').matches(':focus')) {
        for (const {
            control,
            mark
          }
          of slots.values()) mark.after(control)
      } else setTimeout(() => {
        if (!expanded)
          for (const {
              control,
              mark
            }
            of slots.values()) mark.after(control)
      }, 260)
      const keys = {
        PNG: ['print'],
        JPG: ['q', 'print'],
        WEBP: ['lossWeb', 'q'],
        JXL: ['lossJxl', 'q']
      } [fmt]
      if (open)
        for (const key of keys) body.append(slots.get(key).control)
      refreshFormats()
      panel.classList.toggle('expanded', open)
      panel.inert = !open
      row.classList.toggle('opened', open)
      for (const b of formats) {
        b.setAttribute('aria-expanded', String(open && b === active()))
        b.setAttribute('aria-controls', panel.id)
      }
      refreshQuality()
    }

    function refreshQuality() {
      const lossless = (fmt === 'WEBP' && checked('lossWeb')) || (fmt === 'JXL' && checked('lossJxl'))
      body.classList.toggle('noQuality', lossless)
    }

    function move(x, w, instant = false) {
      const right = x >= last
      bar.classList.toggle('leftward', !right)
      if (instant) bar.classList.add('still')
      bar.style.setProperty('--a', x + 'px')
      bar.style.setProperty('--b', (bar.clientWidth - x - w) + 'px')
      last = x
      if (instant) {
        void bar.offsetWidth;
        bar.classList.remove('still')
      }
    }

    function align(instant = false) {
      const a = active()
      if (!a || !a.offsetWidth) return
      if (!gesture) move(a.offsetLeft, a.offsetWidth, instant)
      for (const b of formats) b.setAttribute('aria-pressed', String(b === a))
      if (current !== fmt) {
        current = fmt;
        card(expanded)
      }
      refreshQuality()
    }

    function choose(b) {
      if (b !== active()) {
        fmt = b.textContent;
        update();
        align()
      } else card(!expanded)
    }
    for (const b of formats) {
      b.onclick = e => {
        if (e.detail && ignore) {
          ignore = false;
          return
        }
        choose(b)
      }
      b.onkeydown = e => {
        if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key)) return
        e.preventDefault()
        const all = visible(),
          i = all.indexOf(b)
        const dest = e.key === 'Home' ? all[0] : e.key === 'End' ? all.at(-1) : all[(i + (e.key === 'ArrowRight' ? 1 : -1) + all.length) % all.length]
        dest.focus();
        if (dest !== active()) choose(dest)
      }
    }
    let ignore = false
    bar.onpointerdown = e => {
      if (e.button !== 0 || !e.isPrimary) return
      ignore = false
      const a = active()
      gesture = {
        id: e.pointerId,
        start: e.clientX,
        x: a.offsetLeft,
        w: a.offsetWidth,
        drag: false,
        button: e.target
      }
    }
    bar.onpointermove = e => {
      const g = gesture
      if (!g || g.id !== e.pointerId) return
      const delta = (e.clientX - g.start) * bar.offsetWidth / bar.getBoundingClientRect().width
      if (!g.drag && Math.abs(delta) < 4) return
      if (!g.drag) {
        bar.setPointerCapture(e.pointerId);
        bar.classList.add('pull');
        g.drag = true
      }
      const x = Math.max(3, Math.min(bar.clientWidth - 3 - g.w, g.x + delta))
      const tail = Math.min(22, Math.abs(delta) * .38)
      move(delta > 0 ? x - tail : x, g.w + tail)
    }

    function release(e, cancel = false) {
      const g = gesture
      if (!g || e.pointerId !== g.id) return
      gesture = null
      if (!g.drag) return
      ignore = true;
      bar.classList.remove('pull')
      const x = g.x + g.w / 2 + (e.clientX - g.start) * bar.offsetWidth / bar.getBoundingClientRect().width
      if (!cancel) {
        const dist = b => Math.abs(b.offsetLeft + b.offsetWidth / 2 - x)
        const b = visible().sort((a, b) => dist(a) - dist(b))[0]
        if (b !== active()) choose(b)
      }
      align()
    }
    bar.onpointerup = e => release(e)
    bar.onpointercancel = bar.onlostpointercapture = e => release(e, true)
    panel.querySelector('button').onclick = () => {
      card(false);
      active().focus()
    }
    row.addEventListener('keydown', e => {
      if (e.key === 'Escape' && expanded) {
        e.stopPropagation();
        card(false);
        active().focus()
      }
    })
    observeSize(() => align(true)).observe(bar)
    for (const b of formats) observeSize(() => align(true)).observe(b)
    observeMutations(list => {
      if (list.some(m => m.target !== bar)) align()
    }).observe(bar, {
      subtree: true,
      attributes: true,
      attributeFilter: ['hidden', 'class'],
      childList: true
    })
    for (const k of ['lossWeb', 'lossJxl']) observeMutations(refreshQuality).observe(id(k), {
      attributes: true,
      attributeFilter: ['aria-checked']
    })
    align(true)
  })()


  getJson(saveImageApi + 'formats').then(({
    formats: available
  }) => {
    for (const button of formats) button.disabled = !available.includes(button.textContent)
    refreshFormats()
  }).catch(() => {})
  getJson(saveImageApi + 'roots').then(({ roots }) => {
    if (!ready || !Array.isArray(roots) || !roots.length) return
    saveRoots = roots
    refreshRoots()
    update()
  }).catch(() => {})
  id('gallery').classList.add('empty')
  for (const k of ['save', 'copy', 'expand', 'newTab', 'open']) id(k).disabled = true
  for (const event of ['click', 'input', 'change']) root.addEventListener(event, persist)
  for (const event of ['pointerdown', 'mousedown', 'dblclick', 'wheel', 'keydown', 'dragstart', 'drop', 'click']) root.addEventListener(event, e => e.stopPropagation())

  function refreshTags() {
    for (const token of $('.tags').querySelectorAll('button[data-token]')) {
      token.lastChild.data = l(token.dataset.token) + '  ×'
      token.title = l("Drag or use the arrow keys to reorder. Click to remove.")
    }
    const add = $('.tags select')
    if (!add) return
    add.setAttribute('aria-label', l("Add tag"))
    for (const option of add.options) {
      const phrase = tagNames.find(name => name.toLowerCase() === option.value) || '+ Tag'
      // The text node follows the optional icon.
      const current = Array.from(option.childNodes).find(node => node.nodeType === Node.TEXT_NODE)
      if (current) current.data = l(phrase)
      else option.append(l(phrase))
    }
  }

  function refreshHistory() {
    id('historyLabel').textContent = l("History") + ' · ' + historyList.length
    if (!historyList.length) id('items').textContent = l("Click Save to add the first frame.")
  }

  function refreshWorkflowTitle() {
    id('workflow').title = l(id('workflow').disabled
      ? "Workflow embedding is available for PNG and WebP"
      : "Embed the workflow in the image")
  }

  function refreshStore() {
    id('store').textContent = presetNotice ? '✓ ' + l("Saved") : l("Save preset")
  }

  function refreshFormats() {
    const heading = $('#formatOptions strong')
    if (heading) heading.textContent = l({
      PNG: 'PNG · Lossless',
      JPG: 'JPG · Quality and print',
      WEBP: 'WebP · Compression',
      JXL: 'JPEG XL · Compression',
    }[fmt])
    for (const button of formats) {
      button.title = l(button.disabled
        ? "This server does not have the codec installed"
        : "Choose format. Click it again to open settings.")
    }
  }

  // Capture the English phrases after mounting the shadow tree and its dialogs.
  // Updating text and attributes in place keeps focus and selections intact.
  function captureLabels() {
    const entries = []
    for (const element of root.querySelectorAll('[data-si-text], [data-si-option]')) {
      const phrase = element.textContent
      entries.push(() => { element.textContent = l(phrase) })
    }
    for (const element of root.querySelectorAll('[data-si-attrs]')) {
      for (const name of element.dataset.siAttrs.split(' ')) {
        const phrase = element.getAttribute(name)
        entries.push(() => element.setAttribute(name, l(phrase)))
      }
    }
    return entries
  }

  const labels = captureLabels()
  function refreshLanguage() {
    $('section').lang = locale.lang
    for (const dialog of root.querySelectorAll('dialog')) dialog.lang = locale.lang
    for (const apply of labels) apply()
    refreshWorkflowTitle()
    refreshTags()
    refreshHistory()
    refreshFormats()
    refreshStore()
    if (!historyList.length) id('last').textContent = l("No images saved yet")
    if (feedback) id('feedback').textContent = feedback()
    const caption = $('.viewer-caption')
    if (caption?.dataset.message) caption.textContent = l(caption.dataset.message)
    paintInfo?.()
    paintAsk?.()
    refreshRoots()
    folderPicker.refreshLanguage()
  }

  let paintInfo, paintAsk, feedback, presetNotice
  const stopLocale = watch(() => locale.lang, refreshLanguage, { immediate: true, flush: 'sync' })
  loadState()
  observeSize(resize).observe($('section'))
  return {
    loadState,
    results,
    dispose() {
      ready = false
      stopLocale()
      clearTimeout(presetNotice)
      subscriptions.forEach(s => s.disconnect())
      for (const dlg of root.querySelectorAll('dialog[open]')) dlg.close()
    }
  }
}
