const styles = [
  [/\btransition-all\b/, 'Choose the transition properties this element changes.'],
  [/\bfocus-visible:outline-none\b/, 'Keep a visible outline in forced colors.'],
  [/\bz-\[-?\d+\]/, 'Use a named overlay layer.'],
]

const cleanClasses = [
  [
    /\b(?:bg|text|border|ring|fill|stroke|from|via|to)-(?:slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose)-\d{2,3}\b|\bdark:/,
    'Use a semantic theme token.',
  ],
  [
    /\bwill-change-(?:transform|opacity|scroll|contents|\[)/,
    'Apply will-change only during an active interaction.',
  ],
]

const uiStylePlugin = {
  rules: {
    boundary: {
      meta: {
        type: 'problem',
        schema: [
          {
            type: 'object',
            properties: { clean: { type: 'boolean' } },
            additionalProperties: false,
          },
        ],
        messages: { style: '{{message}}' },
      },
      create(context) {
        const report = (node, message) =>
          context.report({ node, messageId: 'style', data: { message } })
        const clean = context.options[0]?.clean === true
        const checks = clean ? [...styles, ...cleanClasses] : styles
        const feature = context.filename.replaceAll('\\', '/').includes('/features/')
        function check(node, value) {
          if (typeof value !== 'string') return
          for (const [rule, message] of checks) if (rule.test(value)) report(node, message)
        }
        return {
          Literal(node) {
            check(node, node.value)
          },
          TemplateElement(node) {
            check(node, node.value.raw)
          },
          JSXAttribute(node) {
            if (
              feature &&
              node.name.name === 'role' &&
              (clean ? ['dialog', 'alertdialog', 'listbox'] : ['dialog', 'alertdialog']).includes(
                node.value?.value
              )
            )
              report(node, 'Use shared UI primitives for modal or listbox focus and dismissal.')
          },
        }
      },
    },
  },
}

export default uiStylePlugin
