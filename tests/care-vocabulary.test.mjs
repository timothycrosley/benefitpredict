import test from 'node:test';
import assert from 'node:assert/strict';
import {careVocabulary} from '../site/care-vocabulary.js';

const labels = {
  codes:{J3391:0, J0586:0, J9999:0},
  groups:['Medication administered by a provider'],
  drugs:{J0586:['Dysport','per 5 units']},
  source:'https://www.cms.gov/medicare/payment/part-b-drugs/asp-pricing-files'
};

test('authored names, product facts and service groups stay distinct', () => {
  const vocab = careVocabulary({},labels);
  for (const key of ['Lenmeldy','atidarsagene autotemcel','gene therapy','J3391','MLD']) {
    const result = vocab.search(key)[0];
    assert.equal(result.code,'J3391');
    assert.equal(result.unit,'per treatment');
    assert.match(result.summary,/leukodystrophy/);
    assert.equal(result.sources.length,2);
  }
  assert.equal(vocab.info('J0586').title,'Dysport · J0586');
  assert.equal(vocab.info('J0586').unit,'per 5 units');
  assert.deepEqual(vocab.info('J0586').sources,[labels.source]);
  assert.ok(vocab.info('J9999').category);
  assert.equal(vocab.info('J9999').unit,'');
  assert.match(vocab.info('J9999').summary,/broad service category/);
});

test('missing supplemental data preserves known labels without offering missing prices', () => {
  const vocab = careVocabulary({87880:['Lab tests','Rapid strep test · 87880']},null);
  assert.equal(vocab.search('strep')[0].code,'87880');
  assert.equal(vocab.supports('J3391'),false);
  assert.equal(vocab.info('J3391').name,'Lenmeldy gene therapy');
});

test('common searches prioritize distinct names and still allow exact codes', () => {
  const codes = {85025:0,35001:1,35002:1,35003:1,35004:1,35005:1,35006:1,35007:1,35008:1,35009:1,82947:2};
  const vocab = careVocabulary({}, {...labels, codes, groups:['Lab tests','Blood vessel repair','Blood glucose']});
  const results = vocab.search('blood');
  assert.equal(results[0].code,'85025');
  assert.ok(results.slice(0,3).some(entry => entry.code === '82947'));
  assert.equal(vocab.search('35009')[0].code,'35009');
  assert.deepEqual(vocab.search(''),[]);
});

test('provider drug labels require indexed rates and keep tablet searches separate', () => {
  const vocab = careVocabulary({}, {...labels, codes:{J2470:0,J2472:0,J0586:0}});
  assert.deepEqual(vocab.search('pantoprazole').map(e => e.code), ['J2470','J2472']);
  assert.deepEqual(vocab.search('pantoprazole tablet'), []);
  assert.equal(vocab.info('J2470').unit,'per 40 mg');
  assert.equal(vocab.info('J0586').providerDrug,true);
  assert.equal(vocab.search('pantoprazole Baxter')[0].code,'J2472');
});
