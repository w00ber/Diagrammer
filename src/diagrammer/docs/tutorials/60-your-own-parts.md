# Your Own Parts

Changing how a placed part looks, saving a drawing as a new part, editing
the library's parts, and adding folders of parts of your own. About five
minutes.

---

## 1. Restyle one placed part

Double-click a part on the canvas to open the **Edit Part** window. The part
is drawn large; click the piece you want to change (Shift-click adds more)
and set its stroke colour, fill, width or opacity.

The change applies to that one placed part. Other copies, and the part in
the library, are unchanged. **Reset to Default** removes it, and every
change can be undone from the main window.

## 2. Make a part from a selection

Draw something you will want again: a few parts wired together, a shape, a
pasted logo. Select it and choose **File ▸ Create Component from
Selection**, give it a name and a place, and it appears in the library
(press <kbd data-key="file.refresh_libraries">F5</kbd> if it doesn't).
Any port left unconnected becomes a port of the new part.

## 3. Edit a part from the library

The shipped parts live inside the application, so Diagrammer never changes
them. When you edit one and save, it writes **your own copy** to
`~/.diagrammer/components/` and uses that from then on. Your copies show a
small blue dot in the library panel, and the shipped version is always
there to go back to.

- Right-click a part in the library and choose **Open With** to edit its
  SVG in Inkscape, Illustrator or a text editor.
- **Library ▸ Inspect & Validate Component**
  (<kbd data-key="library.inspect_component">Ctrl+I</kbd>) shows the part on
  a grid with its ports, and points out problems that are invisible in a
  drawing program but matter on the canvas: a port a little off the edge,
  a lead that doesn't quite reach its port, a lead at the wrong weight. It
  offers fixes with a before and after preview.
- **Library ▸ Library Overrides** lists every part you have changed,
  compares it with the shipped version, and reverts it.

## 4. Add a folder of parts

**Settings ▸ Libraries ▸ Additional Library Folders** adds any folder of SVG
parts to the library panel, each subfolder a category. This is how the
standalone app picks up parts you draw elsewhere, share with colleagues, or
ask Claude to make. After adding files to a folder, press
<kbd data-key="file.refresh_libraries">F5</kbd>.

**Library ▸ Validate Component Libraries…** checks a whole folder at once.

## 5. Drawing a part from scratch

A part is an ordinary SVG file with named layers (`artwork`, `leads`,
`ports`, and optionally `labels` and `stretch`). The rules that make a
drawing behave well on the canvas, such as where ports go and how wide
leads are, are in the [component specification](../svg-component-spec.md).

---

## Keys from this tutorial

| Key | Does |
|-----|------|
| Double-click a placed part | Edit Part |
| <kbd data-key="library.inspect_component">Ctrl+I</kbd> | Inspect & Validate Component |
| <kbd data-key="file.refresh_libraries">F5</kbd> | Refresh libraries |

The *Placing and Managing Components* and *Making Components* chapters of
the [help](../help.md) have the details.
