# Lucern Master Craft Patterns (`lucern.master_craft_pattern.v1`)

All files in this directory are original cleanroom pedagogical craft exemplars authored under the **Apache-2.0** license for the Lucern Open-Core Curriculum Pack protocol.

## Authoring Standards

1. **Schema**: Every pattern JSON file MUST declare `"schema_version": "lucern.master_craft_pattern.v1"`, `"license": "Apache-2.0"`, valid `grade_band` (`junior | senior | university | intl`), and `strictness_profile` (`junior | senior | university`).
2. **Cleanroom Provenance**: Author original stems, Socratic step ladders, misconception traps, and verification contracts from public syllabus objectives. Never copy proprietary textbook text or commercial item banks.
3. **Progressive Socratic Ladder (Anti-Spoiler)**:
   - At least 3 ordered steps (`step: 1, 2, 3, ...`).
   - Step 1 MUST orient attention or structural framing without leaking the final answer or numeric solution.
4. **Deterministic Verification & Kit v2 Binding**:
   - `verifier_contract` binds to a real `stem_verifiers` plugin + checker and `strictness_profile`.
   - `visual_kit_v2_binding` binds to an audited `html_kit_v2` template in `TEMPLATE_BUILDERS` with schema-valid `default_params`.
5. **Security & Sanitization**: Zero `<script>`, `javascript:`, `on*=` attributes, external HTTP URLs, or unbalanced `$` delimiters. Validate any pattern via:

```bash
python -m deeptutor_cli pack validate --craft-only dt-src/deeptutor/learning/atlas/master_craft_patterns/u_calc/u_calc_craft_sample_01.json
```
