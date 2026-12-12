# GUI blocks

Expose feature-level actions to panels. A panel should be able to request an
update without knowing which child widget currently renders it.

Preserve the user's place during background updates. A device refresh can
replace a provisional phone identity while that phone is selected. An activity
update can regroup the timeline while a filter and selection are in effect.

A highlighted phone becomes the working phone only when the model confirms
selection. Apply a map result or render failure only to the simulation that
requested it, even when the newly selected simulation is waiting for a map.

Treat omitted card fields as partial updates and retain their previous
values. For missing milestone coordinates, preserve the unknown value through
formatting. Zero is a valid coordinate. Keep demonstration rows separate from
sessions the user can actually reopen.

Use explicit show and hide requests for sidebars so repeated actions remain
predictable when more than one control can change visibility.
