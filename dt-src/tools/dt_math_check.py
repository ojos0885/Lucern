"""Bounded, offline rational checks; never a proof of a whole explanation.

Input uses plain arithmetic, not LaTeX or Python execution. Only decimal
literals, named variables, + - * / and small integer powers are supported.
Rational identity is on the COMMON defined domain only. In particular x/x
and 1 must never receive a claim that their original domains are identical.
No eval, symbolic-library parser, imports, attribute lookup or model calls.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass
from fractions import Fraction
import json
from pathlib import Path
import re
import sys
import time

VERSION = "0.1"
MAX_LENGTH, MAX_NODES, MAX_DEPTH = 1024, 128, 24
MAX_VARS, MAX_TERMS, MAX_DEGREE, MAX_BITS = 6, 128, 16, 2048
MAX_OPERATIONS, MAX_SECONDS = 30000, 0.25
NUMBER = re.compile(r"(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d{1,2})?\Z")
NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,15}\Z")


class CheckIssue(Exception):
    def __init__(self, status, reason):
        self.status, self.reason = status, reason


@dataclass
class Budget:
    started: float
    operations: int = 0

    def tick(self, amount=1):
        self.operations += amount
        if self.operations > MAX_OPERATIONS:
            raise CheckIssue("LIMIT_EXCEEDED", "operation_limit")
        if time.monotonic() - self.started > MAX_SECONDS:
            raise CheckIssue("TIMEOUT", "time_limit")

    def fraction(self, value):
        self.tick()
        if max(value.numerator.bit_length(), value.denominator.bit_length()) > MAX_BITS:
            raise CheckIssue("LIMIT_EXCEEDED", "coefficient_size")
        return value


def parse(expression):
    if not isinstance(expression, str) or not expression.strip():
        raise CheckIssue("UNSUPPORTED", "nonempty_expression_string_required")
    expression = expression.strip()
    if len(expression) > MAX_LENGTH:
        raise CheckIssue("LIMIT_EXCEEDED", "expression_length")
    if not expression.isascii() or '#' in expression or '\\' in expression:
        raise CheckIssue("UNSUPPORTED", "plain_ascii_arithmetic_required")
    try:
        root = ast.parse(expression, mode="eval")
    except (SyntaxError, ValueError, RecursionError):
        raise CheckIssue("UNSUPPORTED", "invalid_plain_arithmetic") from None
    stack, names, count = [(root, 0)], set(), 0
    allowed = (ast.Expression, ast.Constant, ast.Name, ast.Load, ast.BinOp,
               ast.UnaryOp, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow,
               ast.USub, ast.UAdd)
    while stack:
        node, depth = stack.pop(); count += 1
        if count > MAX_NODES or depth > MAX_DEPTH:
            raise CheckIssue("LIMIT_EXCEEDED", "syntax_complexity")
        if not isinstance(node, allowed):
            raise CheckIssue("UNSUPPORTED", "operator_or_syntax")
        if isinstance(node, ast.Name):
            if not NAME.fullmatch(node.id):
                raise CheckIssue("UNSUPPORTED", "variable_name")
            names.add(node.id)
        if isinstance(node, ast.Constant):
            literal = ast.get_source_segment(expression, node) or ""
            if type(node.value) not in (int, float) or not NUMBER.fullmatch(literal):
                raise CheckIssue("UNSUPPORTED", "decimal_literals_only")
            if len(literal) > 64:
                raise CheckIssue("LIMIT_EXCEEDED", "literal_length")
        stack.extend((child, depth + 1) for child in ast.iter_child_nodes(node))
    if len(names) > MAX_VARS:
        raise CheckIssue("LIMIT_EXCEEDED", "variable_count")
    return expression, root.body, names


@dataclass
class Rational:
    numerator: dict
    denominator: dict
    # Polynomial expressions that must remain nonzero in the ORIGINAL tree.
    restrictions: list


class Algebra:
    def __init__(self, variables, budget):
        self.variables, self.budget = tuple(variables), budget
        self.unit = (0,) * len(variables)

    def constant(self, value):
        return {self.unit: self.budget.fraction(value)} if value else {}

    def checked(self, polynomial):
        self.budget.tick()
        polynomial = {k: v for k, v in polynomial.items() if v}
        if len(polynomial) > MAX_TERMS:
            raise CheckIssue("LIMIT_EXCEEDED", "polynomial_terms")
        for powers, coefficient in polynomial.items():
            if sum(powers) > MAX_DEGREE:
                raise CheckIssue("LIMIT_EXCEEDED", "polynomial_degree")
            self.budget.fraction(coefficient)
        return polynomial

    def add(self, a, b, sign=1):
        out = dict(a)
        for powers, coefficient in b.items():
            self.budget.tick()
            out[powers] = self.budget.fraction(out.get(powers, Fraction(0)) + sign * coefficient)
        return self.checked(out)

    def mul(self, a, b):
        out = {}
        for ap, ac in a.items():
            for bp, bc in b.items():
                self.budget.tick()
                powers = tuple(x+y for x,y in zip(ap,bp))
                if sum(powers) > MAX_DEGREE:
                    raise CheckIssue("LIMIT_EXCEEDED", "polynomial_degree")
                out[powers] = self.budget.fraction(out.get(powers, Fraction(0)) + ac*bc)
                if len(out) > MAX_TERMS:
                    raise CheckIssue("LIMIT_EXCEEDED", "polynomial_terms")
        return self.checked(out)

    def power(self, a, exponent):
        result = self.constant(Fraction(1))
        for _ in range(exponent):
            result = self.mul(result, a)
        return result

    def build(self, source, node):
        self.budget.tick()
        one = self.constant(Fraction(1))
        if isinstance(node, ast.Constant):
            value = Fraction(ast.get_source_segment(source, node))
            return Rational(self.constant(value), one, [])
        if isinstance(node, ast.Name):
            powers = list(self.unit); powers[self.variables.index(node.id)] = 1
            return Rational({tuple(powers): Fraction(1)}, one, [])
        if isinstance(node, ast.UnaryOp):
            a = self.build(source, node.operand)
            if isinstance(node.op, ast.USub):
                a.numerator = {k: -v for k,v in a.numerator.items()}
            return a
        if not isinstance(node, ast.BinOp):
            raise CheckIssue("UNSUPPORTED", "syntax")
        a = self.build(source, node.left)
        if isinstance(node.op, ast.Pow):
            exponent_node, sign = node.right, 1
            if isinstance(exponent_node, ast.UnaryOp):
                sign = -1 if isinstance(exponent_node.op, ast.USub) else 1
                exponent_node = exponent_node.operand
            if not isinstance(exponent_node, ast.Constant) or type(exponent_node.value) is not int:
                raise CheckIssue("UNSUPPORTED", "literal_integer_power_required")
            exponent = sign * exponent_node.value
            if abs(exponent) > 8:
                raise CheckIssue("LIMIT_EXCEEDED", "power_size")
            if exponent == 0:
                if not a.numerator:
                    raise CheckIssue("UNDEFINED", "zero_to_zero_power")
                # Conservative real-arithmetic domain, not a choice of a
                # combinatorial convention for 0**0.
                return Rational(one,one,a.restrictions+[a.numerator])
            if exponent < 0:
                if not a.numerator:
                    raise CheckIssue("UNDEFINED", "division_by_zero_polynomial")
                return Rational(self.power(a.denominator,-exponent), self.power(a.numerator,-exponent), a.restrictions+[a.numerator])
            return Rational(self.power(a.numerator, exponent), self.power(a.denominator, exponent), a.restrictions)
        b = self.build(source, node.right)
        restrictions = a.restrictions + b.restrictions
        if isinstance(node.op, (ast.Add, ast.Sub)):
            numerator = self.add(self.mul(a.numerator,b.denominator), self.mul(b.numerator,a.denominator), -1 if isinstance(node.op,ast.Sub) else 1)
            return Rational(numerator, self.mul(a.denominator,b.denominator), restrictions)
        if isinstance(node.op, ast.Mult):
            return Rational(self.mul(a.numerator,b.numerator),self.mul(a.denominator,b.denominator),restrictions)
        if isinstance(node.op, ast.Div):
            if not b.numerator:
                raise CheckIssue("UNDEFINED", "division_by_zero_polynomial")
            return Rational(self.mul(a.numerator,b.denominator),self.mul(a.denominator,b.numerator),restrictions+[b.numerator])
        raise CheckIssue("UNSUPPORTED", "operator")

    def substitute(self, polynomial, substitutions):
        result = Fraction(0)
        for powers, coefficient in polynomial.items():
            term = coefficient
            for variable, power in zip(self.variables, powers):
                term = self.budget.fraction(term * substitutions[variable] ** power)
            result = self.budget.fraction(result + term)
        return result

    def value(self, rational, substitutions):
        if any(self.substitute(p,substitutions)==0 for p in rational.restrictions):
            raise CheckIssue("UNDEFINED", "original_domain_excludes_point")
        denominator = self.substitute(rational.denominator,substitutions)
        if denominator == 0:
            raise CheckIssue("UNDEFINED", "denominator_zero_at_point")
        return self.budget.fraction(self.substitute(rational.numerator,substitutions)/denominator)


def scalar(value, budget):
    source, node, names = parse(value)
    if names:
        raise CheckIssue("UNSUPPORTED", "constant_value_required")
    algebra = Algebra([],budget)
    return algebra.value(algebra.build(source,node),{})


def rounded_integer(value, places):
    scaled = value * 10**places
    quotient, remainder = divmod(abs(scaled.numerator), scaled.denominator)
    return (quotient + (2*remainder >= scaled.denominator)) * (-1 if scaled < 0 else 1)


def decimal_string(integer, places):
    sign = '-' if integer < 0 else ''
    digits = str(abs(integer)).zfill(places+1)
    return sign + (digits[:-places]+'.'+digits[-places:] if places else digits)


def check(request):
    budget = Budget(time.monotonic())
    result = {'schema_version':VERSION, 'whole_explanation_verified':False,
              'source_grounding_verified':False, 'human_approved':False}
    try:
        if not isinstance(request,dict):
            raise CheckIssue('UNSUPPORTED','request_object_required')
        kind = request.get('kind')
        if kind == 'rational_identity':
            if set(request) != {'kind','left','right'}:
                raise CheckIssue('UNSUPPORTED','unexpected_or_missing_fields')
            left,right = parse(request['left']),parse(request['right'])
            names = sorted(left[2]|right[2])
            if len(names)>MAX_VARS:
                raise CheckIssue('LIMIT_EXCEEDED','variable_count')
            algebra = Algebra(names,budget)
            a,b = algebra.build(*left[:2]),algebra.build(*right[:2])
            difference = algebra.add(algebra.mul(a.numerator,b.denominator),algebra.mul(b.numerator,a.denominator),-1)
            result.update(status='EQUIVALENT_ON_COMMON_DOMAIN' if not difference else 'NOT_IDENTICAL',
                          domain_equality='NOT_CHECKED',variables=names,
                          original_nonzero_restrictions={'left':len(a.restrictions),'right':len(b.restrictions)},
                          limitation='No equality of original domains, positivity, units, theorem assumptions, piecewise supports or prose follows from this result.')
        elif kind == 'substitution':
            if set(request) != {'kind','expression','values','expected'}:
                raise CheckIssue('UNSUPPORTED','unexpected_or_missing_fields')
            source,node,names = parse(request['expression'])
            if not isinstance(request['values'],dict) or set(request['values']) != names:
                raise CheckIssue('UNSUPPORTED','exact_variable_binding_required')
            substitutions = {k:scalar(v,budget) for k,v in request['values'].items()}
            algebra = Algebra(sorted(names),budget)
            actual = algebra.value(algebra.build(source,node),substitutions)
            expected = scalar(request['expected'],budget)
            result.update(status='MATCH_AT_POINT' if actual==expected else 'MISMATCH_AT_POINT',exact_value=str(actual),limitation='This one point cannot prove an identity or an interval boundary claim.')
        elif kind == 'decimal_rounding':
            if set(request) != {'kind','expression','expected','places','rounding'}:
                raise CheckIssue('UNSUPPORTED','unexpected_or_missing_fields')
            places = request['places']
            if type(places) is not int or not 0<=places<=12 or request['rounding']!='half_up':
                raise CheckIssue('UNSUPPORTED','explicit_half_up_and_places_0_to_12_required')
            actual = scalar(request['expression'],budget)
            expected = scalar(request['expected'],budget)
            rounded = rounded_integer(actual,places)
            result.update(status='MATCH_ROUNDING' if expected==Fraction(rounded,10**places) else 'MISMATCH_ROUNDING',exact_value=str(actual),rounded_value=decimal_string(rounded,places),limitation='Supplied decimal inputs are exact as written. No accuracy is inferred for approximations of constants or functions used to obtain them.')
        else:
            raise CheckIssue('UNSUPPORTED','check_kind')
    except CheckIssue as exc:
        result.update(status=exc.status,reason=exc.reason)
    except (ValueError,ZeroDivisionError,OverflowError,RecursionError):
        result.update(status='UNSUPPORTED',reason='invalid_or_excessive_arithmetic')
    result.update(operations=budget.operations,elapsed_ms=round((time.monotonic()-budget.started)*1000,3))
    return result


def unique_object(pairs):
    obj={}
    for key,value in pairs:
        if key in obj:raise ValueError('duplicate_key')
        obj[key]=value
    return obj


def main():
    if len(sys.argv)!=2:
        raise SystemExit('Usage: python tools/dt_math_check.py request.json (offline; result on stdout)')
    path=Path(sys.argv[1])
    if path.stat().st_size>32768:raise SystemExit('Input exceeds 32 KiB')
    request=json.loads(path.read_text(encoding='utf8'),object_pairs_hook=unique_object,
                       parse_constant=lambda x:(_ for _ in ()).throw(ValueError('nonfinite_json')))
    result=check(request)
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 0 if result['status'] in {'EQUIVALENT_ON_COMMON_DOMAIN','MATCH_AT_POINT','MATCH_ROUNDING'} else 1


if __name__=='__main__':raise SystemExit(main())
