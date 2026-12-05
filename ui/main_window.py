import logging
import math
import sys

from PySide6 import QtCore, QtWidgets

from engine.models import FactoryResult, Item, Recipe
from engine.solver import import_game_data, solve_factory

logger = logging.getLogger(__name__)

class ResourceRow(QtWidgets.QWidget):
    def __init__(self, items_dict: dict[str, Item]):
        super().__init__()

        self.game_items = items_dict

        self.main_layout = QtWidgets.QHBoxLayout(self)

        self.resource_selector = QtWidgets.QComboBox()
        self.resource_selector.setEditable(True)
        for add_item in sorted(self.game_items.values(),
                                key=lambda game_item: game_item.display_name):
            self.resource_selector.addItem(add_item.display_name, add_item.item_name)
        self.resource_selector.setCurrentIndex(-1)
        self.resource_selector.setPlaceholderText("Select Item...")
        self.main_layout.addWidget(self.resource_selector)

        self.resource_quantity = QtWidgets.QDoubleSpinBox()
        self.resource_quantity.setRange(0,1e6)
        self.resource_quantity.setSuffix("/min")
        self.resource_quantity.setDecimals(5)
        self.resource_quantity.setFixedWidth(120)
        self.main_layout.addWidget(self.resource_quantity)

        self.remove_row_button = QtWidgets.QPushButton("-")
        self.remove_row_button.setFixedWidth(25)
        self.main_layout.addWidget(self.remove_row_button)
        self.remove_row_button.clicked.connect(self.request_removal)

    removal_requested = QtCore.Signal(QtWidgets.QWidget)

    def params(self) -> tuple[str, float] | None:
        if self.resource_selector.currentData() is None:
            return None
        else:
            return (self.resource_selector.currentData(), self.resource_quantity.value())

    @QtCore.Slot()
    def request_removal(self):
        self.removal_requested.emit(self)

class ResourceList(QtWidgets.QWidget):
    def __init__(self, items_dict: dict[str, Item]):
        super().__init__()
        self.game_items = items_dict

        self.main_layout = QtWidgets.QVBoxLayout(self)

        self.rows_layout = QtWidgets.QVBoxLayout()
        self.main_layout.addLayout(self.rows_layout)

        self.rows: list[ResourceRow] = []

        self.add_row_button = QtWidgets.QPushButton("Add Available Resource")
        self.main_layout.addWidget(self.add_row_button)

        self.add_row_button.clicked.connect(self.add_row)

        self.add_row()

    @QtCore.Slot()
    def add_row(self):
        new_row = ResourceRow(items_dict=self.game_items)
        self.rows.append(new_row)
        self.rows_layout.addWidget(new_row)
        new_row.removal_requested.connect(self.remove_row)

    @QtCore.Slot(QtWidgets.QWidget)
    def remove_row(self, row: ResourceRow):
        self.rows.remove(row)
        self.rows_layout.removeWidget(row)
        row.deleteLater()

    def get_resources(self):
        resources = {}
        for row in self.rows:
            temp_params = row.params()
            if temp_params is None:
                continue
            class_name, quantity = temp_params
            resources[class_name] = quantity
        return resources

class RecipeList(QtWidgets.QWidget):
    def __init__(self, recipes_dict: dict[str, Recipe]):
        super().__init__()

        self.game_recipes = recipes_dict

        self.main_layout = QtWidgets.QVBoxLayout(self)

        self.status_label = QtWidgets.QLabel("Waiting for calculation")
        self.main_layout.addWidget(self.status_label)

        self.output_rate_label = QtWidgets.QLabel("")
        self.main_layout.addWidget(self.output_rate_label)

        self.table = QtWidgets.QTableWidget()
        self.main_layout.addWidget(self.table)
        self.table.setColumnCount(5)
        self.table.setHorizontalHeaderLabels(["Recipe Name", "Total Clock", "Machine Count", "Clock per Machine", "Exclude"])
        self.table.resizeColumnsToContents()

    def show_results(self, factory_result:FactoryResult, recipes_dict: dict[str, Recipe]):
        self.table.setRowCount(0)

        if factory_result.status != "Optimal":
            self.status_label.setText("Calculation failed")
            self.output_rate_label.setText("")
        else:
            if factory_result.recipe_rates is None:
                raise TypeError("Calculation returned optimal but recipe_rates is None")
            else:
                self.status_label.setText(factory_result.status)
                self.output_rate_label.setText(f'Output rate: {factory_result.output_rate}')
                self.table.setRowCount(len(factory_result.recipe_rates))

            for row_number, (recipe_name, recipe_rate) in enumerate(factory_result.recipe_rates.items()):
                self.add_row(recipe_name, recipe_rate, recipes_dict, row_number)

            self.table.resizeColumnsToContents()

    def add_row(self, recipe_name: str, recipe_rate: float, recipes_dict: dict[str, Recipe], row_number: int):
        name_item = QtWidgets.QTableWidgetItem()
        name_item.setData(QtCore.Qt.ItemDataRole.UserRole, recipe_name)
        name_item.setData(QtCore.Qt.ItemDataRole.DisplayRole, recipes_dict[recipe_name].display_name)
        self.table.setItem(row_number, 0, name_item)

        rate_item = QtWidgets.QTableWidgetItem()
        rate_item.setData(QtCore.Qt.ItemDataRole.DisplayRole, recipe_rate)
        self.table.setItem(row_number, 1, rate_item)

        clock_per_machine_item = QtWidgets.QTableWidgetItem()
        self.table.setItem(row_number, 3, clock_per_machine_item)

        machine_count_box = QtWidgets.QSpinBox()
        self.table.setCellWidget(row_number, 2, machine_count_box)
        machine_count_box.valueChanged.connect(lambda machines: clock_per_machine_item.setData(QtCore.Qt.ItemDataRole.DisplayRole, recipe_rate/machines))
        machine_count_box.setRange(1, 69420)
        # This comes after the above lambda because if the below setValue gets a machine count of 1,
        # it doesn't actually change the value and fire the lambda, so the clock column would otherwise stay empty.
        machine_count_box.setValue(math.ceil(round(recipe_rate,5)))

        veto_button = QtWidgets.QPushButton("✗")
        self.table.setCellWidget(row_number, 4, veto_button)
        veto_button.clicked.connect(lambda checked=False: self.veto_requested.emit(recipe_name))

    veto_requested = QtCore.Signal(str)

class VetoedRecipe(QtWidgets.QWidget):
    def __init__(self, recipes_dict: dict[str, Recipe], recipe_name: str):
        super().__init__()

        self.game_recipes = recipes_dict

        self.recipe_class_name = recipe_name

        self.main_layout = QtWidgets.QHBoxLayout(self)

        self.recipe_name_label = QtWidgets.QLabel(self.game_recipes[recipe_name].display_name)
        self.main_layout.addWidget(self.recipe_name_label)

        self.unveto_button = QtWidgets.QPushButton("✔")
        self.main_layout.addWidget(self.unveto_button)
        self.unveto_button.clicked.connect(self.request_unveto)

    unveto_requested = QtCore.Signal(QtWidgets.QWidget)

    @QtCore.Slot(QtWidgets.QWidget)
    def request_unveto(self):
        self.unveto_requested.emit(self)

class VetoList(QtWidgets.QWidget):
    def __init__(self, recipes_dict: dict[str, Recipe]):
        super().__init__()

        self.game_recipes = recipes_dict

        self.main_layout = QtWidgets.QVBoxLayout(self)

        self.section_title = QtWidgets.QLabel("Excluded Recipes")
        self.main_layout.addWidget(self.section_title)

        self.rows: list[str] = []

class AdequactoryGui(QtWidgets.QWidget):
    def __init__(self, items_dict: dict[str, Item], recipes_dict: dict[str, Recipe]):
        super().__init__()
        self.resize(1080, 360)

        self.recipes_dict = recipes_dict
        self.items_dict = items_dict

        self.setWindowTitle("Adequactory: A Satisfactory Production Calculator")

        self.game_items = items_dict

        self.main_layout = QtWidgets.QVBoxLayout(self)

        self.column_layout = QtWidgets.QHBoxLayout()
        self.main_layout.addLayout(self.column_layout)

        self.column1 = QtWidgets.QGroupBox()
        self.column_layout.addWidget(self.column1)
        self.column1.setTitle("Calculation inputs")
        self.column1_layout = QtWidgets.QVBoxLayout(self.column1)

        self.target_selector = QtWidgets.QComboBox()
        self.target_selector.setEditable(True)
        for add_item in sorted(self.game_items.values(),
                                key=lambda game_item: game_item.display_name):
            self.target_selector.addItem(add_item.display_name, add_item.item_name)

        self.target_label = QtWidgets.QLabel("Select Target Product")
        self.column1_layout.addWidget(self.target_label)
        self.column1_layout.addWidget(self.target_selector)

        self.resources_label = QtWidgets.QLabel("Input Available Resources")
        self.column1_layout.addWidget(self.resources_label)

        self.resource_list = ResourceList(items_dict=self.game_items)
        self.column1_layout.addWidget(self.resource_list)

        self.veto_list = VetoList(recipes_dict)
        self.column1_layout.addWidget(self.veto_list)

        self.column2 = QtWidgets.QGroupBox()
        self.column_layout.addWidget(self.column2)
        self.column2.setTitle("Results")
        self.column2_layout = QtWidgets.QVBoxLayout(self.column2)

        self.recipes_list = RecipeList(recipes_dict)
        self.column2_layout.addWidget(self.recipes_list)
        self.recipes_list.veto_requested.connect(self.veto_recipe)

        self.calculate_button = QtWidgets.QPushButton("Calculate")
        self.main_layout.addWidget(self.calculate_button)
        self.calculate_button.clicked.connect(self.calculate)

    @QtCore.Slot()
    def calculate(self):
        # print(self.resource_list.get_resources())
        target_item = self.target_selector.currentData()
        input_resources = self.resource_list.get_resources()
        solver_results = solve_factory(target_item, input_resources, self.veto_list.rows, self.recipes_dict, self.items_dict)
        logger.debug("SOLVER FUNCTION OUTPUT BELOW")
        logger.debug(solver_results)
        self.recipes_list.show_results(solver_results, self.recipes_dict)

    @QtCore.Slot(str)
    def veto_recipe(self, recipe_name: str):
        new_veto = VetoedRecipe(self.recipes_dict, recipe_name)
        self.veto_list.rows.append(recipe_name)
        self.veto_list.main_layout.addWidget(new_veto)
        new_veto.unveto_requested.connect(self.unveto_recipe)

    @QtCore.Slot(QtWidgets.QWidget)
    def unveto_recipe(self, vetoed_recipe: VetoedRecipe):
        self.veto_list.rows.remove(vetoed_recipe.recipe_class_name)
        self.column1_layout.removeWidget(vetoed_recipe)
        vetoed_recipe.deleteLater()


def main():
    app = QtWidgets.QApplication([])

    items, recipes = import_game_data()

    widget = AdequactoryGui(items, recipes)
    # widget.resize(800,600)
    widget.show()

    sys.exit(app.exec())

if __name__ == "__main__":
    main()
