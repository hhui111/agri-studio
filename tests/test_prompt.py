import sys
from api_agri import gen_img_prompts

script = "草莓种植有技巧，控水控肥是关键，关注我教你种更大更甜的大棚草莓。"
print(gen_img_prompts(script))
