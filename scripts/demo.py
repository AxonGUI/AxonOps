from axonops.testkit import params


def test_param():
    print('MARKER-script-ran')
    assert params().get('value') == 'abc'
