// The learner may narrow each menu using verified evidence. Only values
// from this compiled-in vocabulary ever reach the grammar, never input text.
const menus = {
  主因: ['漏识动作词','动作词义','对象绑定','来源去向','手别工具','指代关系','发生状态','动作次序','重复次数','并行关系','动作拆合','事件遗漏','标准表述','原文定位','证据不足'],
  适用: ['来自同类来源','同物同目标','明确受事','明确去向','相同工具用途','同词同义','同类操作关系','仅此案例'],
  排除反例: ['已有控制','独立新目标','中途打断','作用于工件','目视引导','仅工具名称','仅手臂移动','更换对象','同步扶持','单纯移位','名词成分','动作未发生','明确已执行','证据不全'],
  疑点: ['跨语境词义','跨对象适用性','控制连续性','独立目的','默认假设','案例适用范围']
};
const witnesses = ['甲','乙','丙'];
const literal = JSON.stringify;
const option = s => literal(literal(s));
export function reflectionGrammar(options) {
  if (!Array.isArray(options) || !options.length || options.length > witnesses.length) {
    throw Error('归因证据数量无效');
  }
  const paths = options.map((allowed, i) => {
    const clauses = [literal('{"证据":'+literal(witnesses[i]))];
    for (const [name, pool] of Object.entries(menus)) {
      // Select constants, not strings from the request. Fail closed if the
      // Python validator and the bundled Worker contract are out of sync.
      const selected = allowed[name];
      if (!Array.isArray(selected) || !selected.length || selected.length > pool.length) {
        throw Error('缺少经核实的归因选项');
      }
      const labels = pool.filter(key => selected.includes(key));
      if (labels.length !== selected.length) throw Error('归因选项无效');
      clauses.push(literal(','+literal(name)+':')+' ('+labels.map(option).join(' | ')+')');
    }
    return clauses.join(' ')+' "}"';
  });
  // The model can explicitly decline to generalize on any case.
  paths.push(literal('{"证据":"不足"}'));
  return 'root ::= '+paths.join(' | ');
}
