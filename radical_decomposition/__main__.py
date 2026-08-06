from .decompose import decompose_kanji, decompose_kanji_with_suggestions
from .visual_comparer import render_char_to_canvas, render_radical_id, get_perceptual_hash, best_matches


def test_render_char_to_canvas():
    canvas = render_char_to_canvas("畏")
    canvas.show()

    perh = get_perceptual_hash(radical_id=16)
    print(perh)

    perh2 = get_perceptual_hash(character="ロ")
    print(perh2)

    print(best_matches("ノ"))

# todo test area here
"""
print(decompose_kanji("髭"))
print("")
print(decompose_kanji("罹"))
print("")
print(decompose_kanji("瑳"))
print("")
print(decompose_kanji("壱"))
print("")
print(decompose_kanji("緻"))
print("")
print(decompose_kanji("爵"))
print("")
"""
print(decompose_kanji_with_suggestions("畏"))
print(decompose_kanji_with_suggestions("愛"))
print(decompose_kanji_with_suggestions("囀"))
"""
print("")
print(decompose_kanji("務"))
print("")
print(decompose_kanji("夂"))
print("")
print(decompose_kanji("泳"))
print("")
print(decompose_kanji("碑"))
print("")
print(decompose_kanji("槽"))
print("")
print(decompose_kanji("烏"))
"""

test_render_char_to_canvas()