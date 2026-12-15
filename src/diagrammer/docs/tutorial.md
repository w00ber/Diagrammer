# Diagrammer Tutorial
*040826 J. Aumentado*

## First Steps
Let's build a simple circuit schematic to walk through the basics. We're going to make a simple capacitively-coupled parallel $LCR$ circuit.

When you start the app, the main canvas will be blank. The left sidebar is the component library, where you can drag and drop parts onto the canvas. Which libraries it offers depends on the diagram's **mode**, shown on the **Mode** button at the top of the panel. A new diagram starts in *Circuits · Slides*: the *SLIDES 3pt* library, a selection of electrical components designed for presentation slides with 3 pt wide leads, followed by the shared *flair* and *flowchart* libraries. If the button says something else, click it and choose *Circuits*, then *Slides (3 pt)*. (Folders can also be hidden for good in Settings → Libraries, Ctrl+,.)

![alt text](image-1.png)

With this library visible, you can see either a List or Grid view of the components. Grid view is more compact. Under *SLIDES 3pt / circuits / LCR* are symbols for inductors, capacitors, etc. These are actually thumbnails of the full SVG components. Each thumbnail shows its name as soon as you hover over it (and a part already on the canvas shows its name and library if you rest the pointer on it). Some of the elements have variants and look similar (e.g., maybe different length leads or line weights), so the tooltip is a helpful way to confirm which one you're dragging out. For this, drag out onto the canvas one of each: `IND1`, `CAP1`, and `RES1`, as well as `GND3` from the *SLIDES 3pt / circuits / gnds* and `COAX1_MED` from *SLIDES 3pt / circuits / µwave / coax and twp*. Place the $L, C,$ and $R$ in a row to form a parallel LCR circuit, with the coax feeding in from the left and the ground at the bottom. Grid snapping is on by default, so the components will snap to the nearest grid point as you move them around. 

You can zoom in/out using the mouse scroll wheel, `Ctrl+Plus/Minus`, or the Zoom tool (`Z`). To pan around, hold the middle mouse button and drag. If you want to quickly fit the whole diagram in view, use `Ctrl+0` or `A`. You should see something like this:

![alt text](image-2.png)


### Alt-Click (Opt-Click on Mac) dragging to duplicate
Since we'll also want a coupling capacitor between the coax and the LCR node, we can either drag out another capacitor from the library, or we can copy/paste the existing one. You can use the normal `Ctrl+C/V` shortcuts or you can `Option` (mac)/`Alt` (Win) + click-drag to duplicate. Place the new capacitor between the coax and the LCR node. Since it's by default vertically oriented, we'll need to rotate it 90° so the leads are horizontal. With the capacitor selected, press Space Bar to rotate 90° counter-clockwise. You can rotate in smaller increments with the `R`/`Shift-R` key. 

![alt text](image-3.png)


### Moving things
To move components around, just click and drag them. You can select multiple components by holding `Shift` and clicking on them, or by dragging a selection box around them. Once selected, you can move the whole group together. By default, snapping to a grid is on, so the components will snap to the nearest grid point as you move them. You can toggle it via the menu, Routing → Snap to Grid. You can also snap to other components or to specific angles by holding `Shift` while moving. When you grab a component with ports, the port nearest the cursor will be highlighted. If you grab the component by that port, it will use that port as the point to snap to the grid points. 

If your components aren't yet aligned to the grid, select an end (port) of the component and move it into place so that the the $R$, $L$, and $C$ are aligned as in the picture


### Rotating/flipping/stretching components
#### Rotation
There are two ways to rotate components:
- **90° rotation** with the Space Bar. This is a quick way to rotate in 90° increments. By default, it rotates counter-clockwise, but if you hold Shift while pressing Space, it rotates clockwise instead.
- **Fine rotation** with the `R` key. This rotates in 15° increments for more precise control. Again, holding Shift reverses the direction.

Either kind turns the part about its centre. To turn it about one of its ports instead, hover over that port until its dot turns orange and press the key: the port stays put, and so does any wire attached to it.

#### Flipping
You can flip components horizontally or vertically with the `F` key. Pressing `F` flips horizontally, while `Shift+F` flips vertically. This is useful for components that are symmetrical

### Wiring things together
You can connect components together with wires. Toggle the wire tool with `W` (for wire). In this mode you can connect a port from one component directly to another. A new wire takes the width and colour of the lead it continues (see *Line weights* below); a wire that touches no part at all uses the defaults in Settings → Line Styles. The wires will automatically route orthogonally and shorten leads to meet the component boundaries with nice rounded corners. You can also add manual waypoints by clicking while drawing a wire, and you can drag existing waypoints to adjust the routing. To create a T-junction between two wires, just draw a new wire that connects to the middle of an existing wire.

### Line weights: paper vs. slides
The circuit parts come in two libraries that differ only in line weight: `PAPER_2pt` (2 pt leads, for figures in a paper) and `SLIDES_3pt` (3 pt, which reads better projected). Most parts exist in both with the same name, ports and footprint; these pairs are called **twins**. A wire continues the lead of the part it is attached to, so a diagram reads cleanly when its parts all come from one library.

With **Regularize Wiring** on (the default; toggle with `Shift+W`), a new wire simply takes its lead's width and colour. If you wire a 2 pt lead to a 3 pt one, the wire is still made, and a notice appears beside it. It says which library most of the diagram uses and offers, best choice first:

- **Swap** the odd part to its twin in the other library, so both leads match;
- **Set … lead to …**, which changes just that lead on that one placed part (the library file is never touched);
- **Use 2 pt / Use 3 pt** for the wire alone, marking it as set on purpose;
- **Ignore**.

Some common workflows:

- **Turning a paper figure into a slide:** choose *Slides (3 pt)* from the library panel's **Mode** button (or *Routing → Convert Diagram to Library → Circuits · Slides*). Every part that has a twin is swapped, in one undo step, and the wires that follow those leads are restyled. The diagram is now a Slides diagram, so the library panel offers SLIDES_3pt. The status bar names any part that has no twin. If anything is left over, the Check Wiring panel opens with it.
- **Tidying an older diagram:** *Routing → Check Wiring…* lists every wire that doesn't match its leads. Click a finding to zoom to it, then **Accept** the suggested fix or **Reject** to keep the wire as it is. **Accept all like this** fixes every finding of that kind in one step.
- **Fixing everything at once:** *Routing → Regularize Now…* highlights every wire and part that would change, lists the changes, and applies all of Check Wiring's recommendations in one undo step when you confirm. Wires you kept on purpose (including ones you resized by hand) are left alone unless you tick the dialog's checkbox to include them.
- **One part from the wrong library:** right-click it and choose **Swap to … Twin**. It keeps its place, rotation, flip, stretch and wires.
- **One lead that should look different:** select the part and change that port's lead under **Leads** in the Properties panel. **Reset** puts it back.

Every one of these is undoable. The details are in the help (**F1**, under *Wiring*).



## Annotation
### Math-y annotations

### Shapes: rectangles, ellipses, lines/arrows


## Other useful features
### Importing images
You can paste SVGs directly in the canvas from the clipboard, or use *File → Import SVG Image…*. You can create compound components by right-clicking a selection and choosing "Create Component from Selection". This will bundle the selected items into a new component that you can reuse in the library. This is handy if you have, for instance, a logo or a custom symbol that you want to use across multiple diagrams. 

### Altering the appearance of a component after placement
Although components can be altered by editing the underlying SVG file, you can also make some adjustments directly in the app after placing them on the canvas. For example, you can change the line color and width of a component instance without affecting the original SVG file. To do this, double-click a component to open the **Edit Part** window, where you click the parts of the symbol you want to change.  This allows you to customize the look of individual instances while keeping the original component intact for reuse.

## Exporting
### PDF/SVG/PNG
*File->Export* to save your diagram as a PDF, SVG, or PNG. The PDF and SVG exports are convenient for further editing in vector graphics software, while the PNG export is a quick way to get a raster image for presentations or sharing.

### ...or via the paste buffer
Select what you want and copy it with *Edit → Copy Selection as Image* (**Ctrl+Shift+C**), then paste it directly into another app like PowerPoint, Keynote, Illustrator, Inkscape, etc. The clipboard carries PDF, SVG and PNG at once, so each app takes the best format it understands — a vector graphic just like the PDF/SVG export, without saving and re-importing a file. (Plain **Ctrl+C** copies within Diagrammer only.)

### Export scaling

By default, exports are scaled to **33 %** of the on-screen scene size. Components are designed at large, round-number sizes (e.g. 100 pt strokes, 20 pt grid) for easy SVG authoring, then shrunk automatically on export. A 100 pt object at 33 % becomes ~33 pt in the output file. You can change this in *Settings > Export*. The scale applies to all export formats (SVG, PNG, PDF) and clipboard copies.

## Saving and Loading
Diagrammer saves your work in a custom JSON-based format with the extension `.dgm`. Use *File->Save* to save your diagram, and *File->Open* to load it back up later. This preserves all your components, connections, annotations, and layout. 


## Library Management
### Filesystem libraries
By default, Diagrammer looks for components in the `components/` directory. You can organize your components into subdirectories (e.g., `components/electrical/`, `components/flowchart/`, etc.) and they will appear in the library panel under corresponding categories. If you are using the standalone executable, the location of this directory depends on your OS. On Windows, it's in the same directory as the executable. On macOS, it's inside the app bundle at `Diagrammer.app/Contents/Resources/components/`. Components you save or edit from the app go to `~/.diagrammer/components/` instead, which is checked first, so your copy of a part takes precedence over the shipped one without changing it. You can also specify additional library directories in *Settings → Libraries → Additional Library Folders*.

### Library Table View
The Component Library panel has limited real estate so the thumbnails are limited in size. To see more detail, you can open a "table view" of any category that shows larger thumbnails along with component names and cell borders. To open a table view, right-click on a category in the tree view and select "View as Table", or click the small "table" button in the category header. Each table view opens in a new tab, and you can have multiple tables open at once. Clicking the table button again while its table is showing closes it and takes you back to your diagram. The table itself is read-only, but you can place from it: double-click a part and Diagrammer returns to your diagram with that part following the pointer, ready to drop with a click (Esc cancels).

![Example Table View](image.png)

## Keyboard Shortcuts
Diagrammer is keyboard shortcut heavy by choice. Generally there are a lot of actions available for GUI editors like this and the interface can get VERY cluttered. Once you get the hang of it, keyboard shortcuts can significantly speed up your workflow. The full reference is in [help.md](help.md) (also reachable via **F1** in the app). However, the current defaults are very-much biased towards right-handed users on a QWERTY layout. For this reason, all shortcuts are fully customizable in *Settings->Keyboard Shortcuts* — you can rebind any action to whatever key combination works best for you, and the in-app help reference will reflect your custom bindings.
