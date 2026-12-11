"""Known errors, equivalent forms, domain holes and hostile input controls."""
import importlib.util
from pathlib import Path
import sys

import pytest

spec=importlib.util.spec_from_file_location('bounded_math_check',Path(__file__).resolve().parents[2]/'tools/dt_math_check.py')
m=importlib.util.module_from_spec(spec);sys.modules[spec.name]=m;spec.loader.exec_module(m)

def identity(a,b):return m.check({'kind':'rational_identity','left':a,'right':b})
def point(expression,values,expected):return m.check({'kind':'substitution','expression':expression,'values':values,'expected':expected})
def rounding(expression,expected,places=4):return m.check({'kind':'decimal_rounding','expression':expression,'expected':expected,'places':places,'rounding':'half_up'})

@pytest.mark.parametrize('a,b',[
    ('(x+1)**2','x*x+2*x+1'),('(x-y)*(x+y)','x*x-y*y'),
    ('(x*x-1)/(x-1)','x+1'),('x/x','1'),('1/x+1/y','(x+y)/(x*y)'),
    ('0.1+0.2','0.3'),('2.4*x*x*(2-x)','(12/5)*x**2*(2-x)'),
    ('(21/8)*x*x*(1-x**4)','(21/8)*(x**2-x**6)'),
    ('(7/2)*y**2*y**3','3.5*y**5'),('x**-2','1/(x*x)'),
])
def test_known_equivalent_forms_do_not_claim_full_domain_or_answer_approval(a,b):
    r=identity(a,b)
    assert r['status']=='EQUIVALENT_ON_COMMON_DOMAIN'
    assert r['domain_equality']=='NOT_CHECKED'
    assert not r['whole_explanation_verified'] and not r['source_grounding_verified'] and not r['human_approved']

@pytest.mark.parametrize('a,b',[
    ('(x+1)**2','x*x+1'),('(x+y)**2','x*x+y*y'),
    ('21/4','7/4'),('1-2.5066*(0.8413-0.5)','0.1444'),
    ('x**2','x'),('x/y','y/x'),('x*(1-x**4)','x*x*(1-x**4)'),
])
def test_known_wrong_algebra_is_not_a_pass(a,b):
    assert identity(a,b)['status']=='NOT_IDENTICAL'

@pytest.mark.parametrize('expression,values',[
    ('x/x',{'x':'0'}),('(x*x-1)/(x-1)',{'x':'1'}),
    ('(1/x)*0',{'x':'0'}),('1/(x/x)',{'x':'0'}),
    ('(1/x)**0',{'x':'0'}),('x**0',{'x':'0'}),
    ('x**-1',{'x':'0'}),('0**0',{}),
])
def test_cancellation_must_not_remove_original_domain_holes(expression,values):
    assert point(expression,values,'1')['status']=='UNDEFINED'

@pytest.mark.parametrize('expression,values,expected',[
    ('(x*x-1)/(x-1)',{'x':'2'},'3'),
    ('(21/4)*x*x*y',{'x':'1/2','y':'1/2'},'21/32'),
    ('x**0',{'x':'-1'},'1'),('x**2',{'x':'-1'},'1'),
    ('1/x',{'x':'2'},'1/2'),('0.1+0.2',{},'0.3'),
])
def test_exact_point_substitution_not_global_claim(expression,values,expected):
    assert point(expression,values,expected)['status']=='MATCH_AT_POINT'

def test_a_single_matching_point_does_not_grant_identity():
    assert point('x*x',{'x':'1'},'1')['status']=='MATCH_AT_POINT'
    assert identity('x*x','x')['status']=='NOT_IDENTICAL'
    assert point('x*x',{'x':'2'},'2')['status']=='MISMATCH_AT_POINT'

@pytest.mark.parametrize('expression,expected,places,rounded',[
    ('1-2.5066*(0.8413-0.5)','0.1444',4,'0.1445'),
    ('1-2.5066282746310005*(0.84134-0.5)','0.14437',5,'0.14439'),
    ('0.99995','0.9999',4,'1.0000'),
])
def test_original_probability_decimal_errors_and_carry_detected(expression,expected,places,rounded):
    r=rounding(expression,expected,places)
    assert r['status']=='MISMATCH_ROUNDING' and r['rounded_value']==rounded

@pytest.mark.parametrize('expression,expected,places',[
    ('1-2.5066*(0.8413-0.5)','0.1445',4),
    ('1-2.5066282746310005*(0.84134-0.5)','0.14439',5),
    ('0.1443756081078512','0.1444',4),
    ('1/3','0.3333',4),('1.005','1.01',2),('-1.005','-1.01',2),
    ('-0.00001','0',4),('2.5','3',0),
])
def test_rounding_explicit_precision_and_ties(expression,expected,places):
    r=rounding(expression,expected,places)
    assert r['status']=='MATCH_ROUNDING'
    assert 'No accuracy is inferred' in r['limitation']

@pytest.mark.parametrize('expression',[
    '__import__("os").system("whoami")','x.__class__','[x for x in range(3)]',
    'lambda: 1','(a:=1)','True','"1"','1j','1//2','1%2','1<<2',
    'sin(x)','sqrt(x)','abs(x)','x**0.5','x**y','x if x>0 else -x',
    r'\frac{1}{2}','1_000','0xff','ⅹ+1','a[0]',
])
def test_untrusted_or_unsupported_input_has_explicit_status(expression):
    assert identity(expression,'1')['status']=='UNSUPPORTED'

@pytest.mark.parametrize('expression',[
    '9'*100,'x**1000000000','x**8*x**8*x',
    '+'.join(['x']*100),'a+b+c+d+e+f+g','('+('x+'*600)+'1)',
    '(a+b+c+d+e+f)**8',
])
def test_resource_bounds(expression):
    assert identity(expression,'1')['status'] in {'LIMIT_EXCEEDED','TIMEOUT'}

def test_timeout_explicit(monkeypatch):
    times=iter([0,1,1]);monkeypatch.setattr(m.time,'monotonic',lambda:next(times,1))
    assert identity('x+1','1+x')['status']=='TIMEOUT'

def test_operation_limit_explicit(monkeypatch):
    monkeypatch.setattr(m,'MAX_OPERATIONS',3)
    assert identity('x+1','1+x')['status']=='LIMIT_EXCEEDED'

@pytest.mark.parametrize('payload',[
    None,{},[],{'kind':'proof','expression':'x'},
    {'kind':'substitution','expression':'x','values':{},'expected':'1'},
    {'kind':'substitution','expression':'x','values':{'x':'1','y':'2'},'expected':'1'},
    {'kind':'substitution','expression':'x','values':{'x':1},'expected':'1'},
    {'kind':'decimal_rounding','expression':'1','expected':'1','places':True,'rounding':'half_up'},
    {'kind':'decimal_rounding','expression':'1','expected':'1','places':2,'rounding':'implicit'},
    {'kind':'rational_identity','left':'x','right':'x','assume':'all real numbers'},
])
def test_no_silent_coercion_unsupported_assumptions_or_unbound_variables(payload):
    assert m.check(payload)['status']=='UNSUPPORTED'

def test_duplicate_fields_rejected():
    with pytest.raises(ValueError,match='duplicate_key'):
        m.unique_object([('kind','a'),('kind','b')])
