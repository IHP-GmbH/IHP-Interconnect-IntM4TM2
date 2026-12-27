# IHP-Interconnect-IntM4TM2

The interconnect PDK for chiplet-on-interposer assembly in the IHP Open ADK flow. It holds
the post-fabrication elements that join a chiplet to the IHP IntM4TM2 interposer (Cu
pillars, solder bumps and microbumps) as a method registry that the assembly tools, the 3D
view and the assembly DRC read, so the bumping method can change without touching the
interposer PDK.

IHP applies the same methods, with the same parameters, to IHP SG13G2 and IHP SG13CMOS5L
dies; each method lists the die processes it attaches as `die_processes`.

A method's `connection_stack.layers` are listed bottom (interposer side) first. That order is
the .chiplet format's rule for `connection_stacks` (CHIPLET_FORMAT_SPEC.md, section
"Connection Stacks", in the chiplet-spec repository); this registry follows it and states no
order of its own.

Layer heights are as placed, before reflow: the 80 um of `sbump_sac305` is the ball before
reflow. The reflowed height, like the under-bump metallization and the reflow profile, is the
bumping provider's and is not stated in this registry.

## Use

It runs in the ADK-Tools image. The container page,
https://ihp-open-adk-docs.readthedocs.io/en/latest/install/01_container.html, says how to get
the image and open a shell in it. In that shell:

```bash
/opt/adk-tools/venv/bin/python3 \
    "$INTERCONNECT_PDK_ROOT/libs.tech/openroad/python/bump_lef_generator.py" \
    cupillar_opt1 TopMetal2
```

This renders the OpenROAD bump macro of one method against the routing layer of a die
technology; in the image this PDK is `$INTERCONNECT_PDK_ROOT`.

## Documentation

The full documentation is at
https://ihp-open-adk-docs.readthedocs.io/en/latest/tools/06_interconnect_pdk.html

## Release

Released as part of the IHP Open ADK. The release page lists the commit of every
repository in each release:
https://ihp-open-adk-docs.readthedocs.io/en/latest/install/00_release.html

This PDK has its own version number, in VERSION. The release tag, such as v2027.01, names the
whole set of tools. CITATION.cff says how to cite this PDK.

## License

Apache-2.0. See `LICENSE`.
