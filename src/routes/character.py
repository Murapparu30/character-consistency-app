import os
import json
import uuid
from datetime import datetime
from flask import Blueprint, request, jsonify, current_app, send_file
from werkzeug.utils import secure_filename
from PIL import Image
import openai
import zipfile
import tempfile
import shutil

character_bp = Blueprint('character', __name__)

# 許可されるファイル拡張子
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg'}
MAX_FILE_SIZE = 10 * 1024 * 1024  # 10MB

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def analyze_character_image(image_path):
    """画像からキャラクターの特徴を分析する"""
    try:
        # 画像を開いて基本情報を取得
        with Image.open(image_path) as img:
            width, height = img.size
            mode = img.mode
        
        # OpenAI Vision APIを使用してキャラクターの特徴を分析
        with open(image_path, "rb") as image_file:
            import base64
            base64_image = base64.b64encode(image_file.read()).decode('utf-8')
        
        client = openai.OpenAI()
        response = client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": "このキャラクター画像を詳細に分析し、以下の特徴を抽出してください：\n1. 全体的なスタイル（カートゥーン、リアル、アニメなど）\n2. 体の色\n3. 目の特徴\n4. 口の特徴\n5. 耳の形状\n6. 体の形状\n7. 手足の特徴\n8. その他の特徴\n9. 現在の表情\n10. 現在のポーズ\n\nJSON形式で回答してください。"
                        },
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/jpeg;base64,{base64_image}"
                            }
                        }
                    ]
                }
            ],
            max_tokens=1000
        )
        
        # レスポンスからJSON部分を抽出
        content = response.choices[0].message.content
        # JSONの開始と終了を見つける
        start = content.find('{')
        end = content.rfind('}') + 1
        if start != -1 and end != 0:
            json_str = content[start:end]
            analysis = json.loads(json_str)
        else:
            # JSONが見つからない場合のフォールバック
            analysis = {
                "style": "cartoon",
                "body_color": "cream",
                "eyes": "small black dots",
                "mouth": "small line",
                "ears": "long upright",
                "body_shape": "round",
                "limbs": "short and simple",
                "other_features": "simple design",
                "expression": "neutral",
                "pose": "sitting"
            }
        
        return {
            "success": True,
            "analysis": analysis,
            "image_info": {
                "width": width,
                "height": height,
                "mode": mode
            }
        }
    except Exception as e:
        return {
            "success": False,
            "error": str(e)
        }

def generate_character_variations(base_analysis, reference_image_path):
    """キャラクターのバリエーションを生成する"""
    try:
        # ベースプロンプトを構築
        base_prompt = f"A {base_analysis.get('style', 'cartoon')} character with {base_analysis.get('body_color', 'cream')} body color, {base_analysis.get('eyes', 'small eyes')}, {base_analysis.get('mouth', 'small mouth')}, {base_analysis.get('ears', 'ears')}, {base_analysis.get('body_shape', 'round')} body shape, {base_analysis.get('limbs', 'simple limbs')}, white background, clean, minimalist"
        
        # 表情とポーズのバリエーション
        variations = [
            {"type": "expression", "name": "happy", "prompt": f"{base_prompt}, happy smiling expression"},
            {"type": "expression", "name": "sad", "prompt": f"{base_prompt}, sad expression with downturned mouth"},
            {"type": "expression", "name": "surprised", "prompt": f"{base_prompt}, surprised expression with wide eyes"},
            {"type": "expression", "name": "angry", "prompt": f"{base_prompt}, angry expression with furrowed brows"},
            {"type": "pose", "name": "standing", "prompt": f"{base_prompt}, standing pose"},
            {"type": "pose", "name": "running", "prompt": f"{base_prompt}, running pose"},
            {"type": "pose", "name": "jumping", "prompt": f"{base_prompt}, jumping pose"},
            {"type": "pose", "name": "waving", "prompt": f"{base_prompt}, waving hand pose"},
        ]
        
        generated_images = []
        client = openai.OpenAI()
        
        for i, variation in enumerate(variations):
            try:
                response = client.images.generate(
                    model="dall-e-3",
                    prompt=variation["prompt"],
                    size="1024x1024",
                    quality="standard",
                    n=1,
                )
                
                # 画像URLから画像をダウンロード
                import requests
                image_response = requests.get(response.data[0].url)
                
                # 一意のファイル名を生成
                filename = f"{variation['type']}_{variation['name']}_{uuid.uuid4().hex[:8]}.png"
                filepath = os.path.join(tempfile.gettempdir(), filename)
                
                with open(filepath, 'wb') as f:
                    f.write(image_response.content)
                
                generated_images.append({
                    "type": variation["type"],
                    "name": variation["name"],
                    "prompt": variation["prompt"],
                    "filepath": filepath,
                    "filename": filename
                })
                
            except Exception as e:
                print(f"Error generating {variation['name']}: {str(e)}")
                continue
        
        return {
            "success": True,
            "images": generated_images
        }
    except Exception as e:
        return {
            "success": False,
            "error": str(e)
        }

@character_bp.route('/upload', methods=['POST'])
def upload_character():
    """キャラクター画像をアップロードして分析する"""
    if 'file' not in request.files:
        return jsonify({"error": "ファイルが選択されていません"}), 400
    
    file = request.files['file']
    if file.filename == '':
        return jsonify({"error": "ファイルが選択されていません"}), 400
    
    if not allowed_file(file.filename):
        return jsonify({"error": "サポートされていないファイル形式です"}), 400
    
    # ファイルサイズチェック
    file.seek(0, os.SEEK_END)
    file_size = file.tell()
    file.seek(0)
    
    if file_size > MAX_FILE_SIZE:
        return jsonify({"error": "ファイルサイズが大きすぎます（最大10MB）"}), 400
    
    # ファイルを保存
    filename = secure_filename(file.filename)
    unique_filename = f"{uuid.uuid4().hex}_{filename}"
    filepath = os.path.join(tempfile.gettempdir(), unique_filename)
    file.save(filepath)
    
    # 画像を分析
    analysis_result = analyze_character_image(filepath)
    
    if analysis_result["success"]:
        # セッション情報を保存（実際のアプリではデータベースやセッションストレージを使用）
        session_id = str(uuid.uuid4())
        session_data = {
            "session_id": session_id,
            "original_image": filepath,
            "analysis": analysis_result["analysis"],
            "image_info": analysis_result["image_info"],
            "created_at": datetime.now().isoformat()
        }
        
        # 一時的にファイルに保存（実際のアプリではRedisやデータベースを使用）
        session_file = os.path.join(tempfile.gettempdir(), f"session_{session_id}.json")
        with open(session_file, 'w', encoding='utf-8') as f:
            json.dump(session_data, f, ensure_ascii=False, indent=2)
        
        return jsonify({
            "success": True,
            "session_id": session_id,
            "analysis": analysis_result["analysis"],
            "image_info": analysis_result["image_info"]
        })
    else:
        # エラーの場合、アップロードされたファイルを削除
        if os.path.exists(filepath):
            os.remove(filepath)
        return jsonify({"error": analysis_result["error"]}), 500

@character_bp.route('/generate', methods=['POST'])
def generate_character_sheet():
    """キャラクターシートを生成する"""
    data = request.get_json()
    session_id = data.get('session_id')
    
    if not session_id:
        return jsonify({"error": "セッションIDが必要です"}), 400
    
    # セッションデータを読み込み
    session_file = os.path.join(tempfile.gettempdir(), f"session_{session_id}.json")
    if not os.path.exists(session_file):
        return jsonify({"error": "セッションが見つかりません"}), 404
    
    with open(session_file, 'r', encoding='utf-8') as f:
        session_data = json.load(f)
    
    # キャラクターバリエーションを生成
    generation_result = generate_character_variations(
        session_data["analysis"], 
        session_data["original_image"]
    )
    
    if generation_result["success"]:
        # セッションデータを更新
        session_data["generated_images"] = generation_result["images"]
        session_data["updated_at"] = datetime.now().isoformat()
        
        with open(session_file, 'w', encoding='utf-8') as f:
            json.dump(session_data, f, ensure_ascii=False, indent=2)
        
        # 画像データをbase64エンコードして返す
        images_data = []
        for img in generation_result["images"]:
            try:
                with open(img["filepath"], "rb") as f:
                    import base64
                    image_data = base64.b64encode(f.read()).decode('utf-8')
                    images_data.append({
                        "type": img["type"],
                        "name": img["name"],
                        "prompt": img["prompt"],
                        "filename": img["filename"],
                        "data": f"data:image/png;base64,{image_data}"
                    })
            except Exception as e:
                print(f"Error encoding image {img['filename']}: {str(e)}")
                continue
        
        return jsonify({
            "success": True,
            "images": images_data
        })
    else:
        return jsonify({"error": generation_result["error"]}), 500

@character_bp.route('/export/<session_id>', methods=['GET'])
def export_character_data(session_id):
    """キャラクターデータをエクスポートする"""
    # セッションデータを読み込み
    session_file = os.path.join(tempfile.gettempdir(), f"session_{session_id}.json")
    if not os.path.exists(session_file):
        return jsonify({"error": "セッションが見つかりません"}), 404
    
    with open(session_file, 'r', encoding='utf-8') as f:
        session_data = json.load(f)
    
    if "generated_images" not in session_data:
        return jsonify({"error": "生成された画像がありません"}), 400
    
    # ZIPファイルを作成
    zip_filename = f"character_sheet_{session_id}.zip"
    zip_filepath = os.path.join(tempfile.gettempdir(), zip_filename)
    
    with zipfile.ZipFile(zip_filepath, 'w') as zipf:
        # 元画像を追加
        if os.path.exists(session_data["original_image"]):
            zipf.write(session_data["original_image"], "original.png")
        
        # 生成された画像を追加
        for img in session_data["generated_images"]:
            if os.path.exists(img["filepath"]):
                zipf.write(img["filepath"], f"generated/{img['filename']}")
        
        # プロンプトデータをJSONファイルとして追加
        prompts_data = {
            "analysis": session_data["analysis"],
            "prompts": [
                {
                    "type": img["type"],
                    "name": img["name"],
                    "prompt": img["prompt"],
                    "filename": img["filename"]
                }
                for img in session_data["generated_images"]
            ]
        }
        
        prompts_json = json.dumps(prompts_data, ensure_ascii=False, indent=2)
        zipf.writestr("prompts.json", prompts_json)
        
        # キャラクター設定をテキストファイルとして追加
        character_info = f"""キャラクター設定

分析結果:
スタイル: {session_data['analysis'].get('style', 'N/A')}
体の色: {session_data['analysis'].get('body_color', 'N/A')}
目の特徴: {session_data['analysis'].get('eyes', 'N/A')}
口の特徴: {session_data['analysis'].get('mouth', 'N/A')}
耳の形状: {session_data['analysis'].get('ears', 'N/A')}
体の形状: {session_data['analysis'].get('body_shape', 'N/A')}
手足の特徴: {session_data['analysis'].get('limbs', 'N/A')}
その他の特徴: {session_data['analysis'].get('other_features', 'N/A')}

生成日時: {session_data.get('created_at', 'N/A')}
更新日時: {session_data.get('updated_at', 'N/A')}
"""
        zipf.writestr("character_info.txt", character_info)
    
    return send_file(zip_filepath, as_attachment=True, download_name=zip_filename)

@character_bp.route('/regenerate', methods=['POST'])
def regenerate_image():
    """特定の画像を再生成する"""
    data = request.get_json()
    session_id = data.get('session_id')
    image_type = data.get('type')
    image_name = data.get('name')
    custom_prompt = data.get('custom_prompt')
    
    if not all([session_id, image_type, image_name]):
        return jsonify({"error": "必要なパラメータが不足しています"}), 400
    
    # セッションデータを読み込み
    session_file = os.path.join(tempfile.gettempdir(), f"session_{session_id}.json")
    if not os.path.exists(session_file):
        return jsonify({"error": "セッションが見つかりません"}), 404
    
    with open(session_file, 'r', encoding='utf-8') as f:
        session_data = json.load(f)
    
    # プロンプトを構築
    if custom_prompt:
        prompt = custom_prompt
    else:
        base_analysis = session_data["analysis"]
        base_prompt = f"A {base_analysis.get('style', 'cartoon')} character with {base_analysis.get('body_color', 'cream')} body color, {base_analysis.get('eyes', 'small eyes')}, {base_analysis.get('mouth', 'small mouth')}, {base_analysis.get('ears', 'ears')}, {base_analysis.get('body_shape', 'round')} body shape, {base_analysis.get('limbs', 'simple limbs')}, white background, clean, minimalist"
        
        if image_type == "expression":
            if image_name == "happy":
                prompt = f"{base_prompt}, happy smiling expression"
            elif image_name == "sad":
                prompt = f"{base_prompt}, sad expression with downturned mouth"
            elif image_name == "surprised":
                prompt = f"{base_prompt}, surprised expression with wide eyes"
            elif image_name == "angry":
                prompt = f"{base_prompt}, angry expression with furrowed brows"
            else:
                prompt = f"{base_prompt}, {image_name} expression"
        elif image_type == "pose":
            prompt = f"{base_prompt}, {image_name} pose"
        else:
            prompt = base_prompt
    
    try:
        client = openai.OpenAI()
        response = client.images.generate(
            model="dall-e-3",
            prompt=prompt,
            size="1024x1024",
            quality="standard",
            n=1,
        )
        
        # 画像URLから画像をダウンロード
        import requests
        image_response = requests.get(response.data[0].url)
        
        # 一意のファイル名を生成
        filename = f"{image_type}_{image_name}_{uuid.uuid4().hex[:8]}.png"
        filepath = os.path.join(tempfile.gettempdir(), filename)
        
        with open(filepath, 'wb') as f:
            f.write(image_response.content)
        
        # 画像をbase64エンコード
        with open(filepath, "rb") as f:
            import base64
            image_data = base64.b64encode(f.read()).decode('utf-8')
        
        # セッションデータを更新
        if "generated_images" not in session_data:
            session_data["generated_images"] = []
        
        # 既存の同じタイプ・名前の画像を置き換え
        updated = False
        for i, img in enumerate(session_data["generated_images"]):
            if img["type"] == image_type and img["name"] == image_name:
                # 古いファイルを削除
                if os.path.exists(img["filepath"]):
                    os.remove(img["filepath"])
                
                session_data["generated_images"][i] = {
                    "type": image_type,
                    "name": image_name,
                    "prompt": prompt,
                    "filepath": filepath,
                    "filename": filename
                }
                updated = True
                break
        
        if not updated:
            session_data["generated_images"].append({
                "type": image_type,
                "name": image_name,
                "prompt": prompt,
                "filepath": filepath,
                "filename": filename
            })
        
        session_data["updated_at"] = datetime.now().isoformat()
        
        with open(session_file, 'w', encoding='utf-8') as f:
            json.dump(session_data, f, ensure_ascii=False, indent=2)
        
        return jsonify({
            "success": True,
            "image": {
                "type": image_type,
                "name": image_name,
                "prompt": prompt,
                "filename": filename,
                "data": f"data:image/png;base64,{image_data}"
            }
        })
        
    except Exception as e:
        return jsonify({"error": str(e)}), 500

