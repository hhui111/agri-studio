"""generate_fast_mix 不得把已导入的音色模块再标成局部变量。"""
import api_matrix_publish


def test_generate_fast_mix_does_not_locally_bind_voice_modules():
    code = api_matrix_publish.generate_fast_mix.__code__
    shadowed = {"api_voice_roles", "api_local_voice_engines"} & set(code.co_varnames)
    assert not shadowed, f"local import shadows module globals: {sorted(shadowed)}"
